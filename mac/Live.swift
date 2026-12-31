import AppKit
import AVFoundation
import Metal

private struct MonitorError: LocalizedError {
    let message:String
    init(_ text:String){message=text}
    var errorDescription:String? {message}
}

private struct PipePacket {
    let data:Data
    var texture:MTLTexture?
}

// Only the primary worker owns the extracted chart and the audio decoder.
// Video workers reuse its gapless, decoded sample count.
private struct PreviewSource:Decodable {
    let preview_source:String
    let track_seconds:Double
    let chart_sha256:String
    let renderer:String
    let preview_heads:[Int]
    let preview_kinds:[Int]
    let approach_seconds:Double
    let clock_times:[Double]
}

// An extra renderer is useful when many overlapping guides approach the
// judgement line. Build these intervals only on load or a note-rate change.
struct PreviewDensity {
    private(set) var bursts=[ClosedRange<Double>]()
    init(heads:[Int]=[],approach:Double=0,height:Int=1080) {
        // At 1080p the measured cost crosses a two-worker 120 Hz budget
        // around 22 simultaneous guides. Smaller frames allow more overlap.
        let count=height>=1080 ? 22 : 40
        guard heads.count>=count else {return}
        for i in (count-1)..<heads.count {
            let start=Double(heads[i])/1000-approach
            let end=Double(heads[i-count+1])/1000
            guard start<=end else {continue}
            if let last=bursts.last,start<=last.upperBound+1 {
                bursts[bursts.count-1]=last.lowerBound...end
            } else {bursts.append(start...end)}
        }
    }
    func isBusy(at time:Double,speed:Double)->Bool {
        let ahead=time+1.25*speed
        return bursts.contains{$0.lowerBound<=ahead && $0.upperBound>=time}
    }
}

// The renderer writes to a free slot. The backing storage remains pinned
// until all consumers of the frame release it, including the display queue.
// The helper removes the POSIX name immediately after mapping.
private final class PixelSlot {
    let name="/mrs_"+UUID().uuidString.prefix(21)
    let ptr:UnsafeMutableRawPointer
    let size:Int
    static let count=6
    private let length:Int
    private let buffer:MTLBuffer?
    private var textures:[MTLTexture?]
    private let lock=NSLock()
    private var available=Array(0..<count)
    var hasSpace:Bool {
        lock.lock();defer {lock.unlock()}
        return !available.isEmpty
    }
    func take()->Int? {
        lock.lock();defer {lock.unlock()}
        return available.popLast()
    }
    func release(_ i:Int){
        lock.lock();available.append(i);lock.unlock()
    }
    func lease(_ i:Int,_ n:Int)->PipePacket {
        let data=Data(bytesNoCopy:ptr.advanced(by:i*size),count:n,
                      deallocator:.custom{[self] _,_ in release(i)})
        return PipePacket(data:data,texture:textures[i])
    }
    init?(height:Int){
        // Metal imports whole VM pages. The wire format still uses six
        // contiguous slots at the preview resolution. Pad only the end.
        guard [540,720,1080].contains(height) else {return nil}
        let width=height*16/9
        size=width*height*4
        let page=Int(getpagesize())
        length=(size*Self.count+page-1)/page*page
        let fd=mai_create_shm(name)
        guard fd>=0 else {return nil}
        defer {Darwin.close(fd)}
        guard ftruncate(fd,off_t(length))==0,
              let mapped=mmap(nil,length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0),mapped != MAP_FAILED else {
            shm_unlink(name);return nil
        }
        ptr=mapped
        textures=Array(repeating:nil,count:Self.count)
        let device=MTLCreateSystemDefaultDevice()
        buffer=device?.makeBuffer(bytesNoCopy:mapped,length:length,options:.storageModeShared,
                                  deallocator:{address,size in munmap(address,size)})
        if let device,let buffer {
            let alignment=device.minimumLinearTextureAlignment(for:.rgba8Unorm)
            guard alignment>0,size%alignment==0,(width*4)%alignment==0 else {return}
            let desc=MTLTextureDescriptor.texture2DDescriptor(pixelFormat:.rgba8Unorm,width:width,height:height,mipmapped:false)
            desc.usage = .shaderRead
            desc.storageMode = .shared
            for i in textures.indices {
                textures[i]=buffer.makeTexture(descriptor:desc,offset:i*size,bytesPerRow:width*4)
            }
        }
    }
    deinit {
        if buffer==nil {munmap(ptr,length)}
        shm_unlink(name)
    }
}

// All pipe I/O is serialized off the main thread. A reply is a signed byte
// count followed by uncompressed pixels, planar PCM, or UTF-8 diagnostics.
private final class FramePipe {
    private let task=Process()
    private let pixels:PixelSlot?
    var hasRoom:Bool {pixels?.hasSpace ?? true}
    private let queue=DispatchQueue(label:"local.mairhythm.frames",qos:.userInteractive)
    private let input:FileHandle
    private let output:FileHandle
    private let diagnostic:URL
    private var closed=false

    init(home:URL,temp:URL,arguments:[String],height:Int,source:PreviewSource?=nil) throws {
        pixels=PixelSlot(height:height)
        signal(SIGPIPE,SIG_IGN)
        let pipeIn=Pipe(),pipeOut=Pipe()
        input=pipeIn.fileHandleForWriting
        output=pipeOut.fileHandleForReading
        diagnostic=temp.appendingPathComponent(UUID().uuidString+".log")
        FileManager.default.createFile(atPath:diagnostic.path,contents:nil)
        let log=try FileHandle(forWritingTo:diagnostic)
        defer {try? log.close()}
        task.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        task.currentDirectoryURL=home
        task.arguments=["-s","-B","-u",home.appendingPathComponent("make.py").path]+arguments+["--live"]
        var env=ProcessInfo.processInfo.environment
        env["PYTHONIOENCODING"]="utf-8"
        env["PYTHONPATH"]=home.appendingPathComponent("lib").path
        env["MAI_PREVIEW_HEIGHT"]=String(height)
        env["MAI_PREVIEW_SOURCE"]=source?.preview_source
        env["MAI_PREVIEW_SECONDS"]=source.map{String($0.track_seconds)}
        env["MAI_PREVIEW_DIGEST"]=source?.chart_sha256
        env["MAI_PREVIEW_CLOCK"]=source.map{$0.clock_times.isEmpty ? "0":"1"}
        if let pixels {env["MAI_PREVIEW_SHM"]=pixels.name}
        else {env.removeValue(forKey:"MAI_PREVIEW_SHM")}
        task.environment=env
        task.standardInput=pipeIn
        task.standardOutput=pipeOut
        task.standardError=log
        try task.run()
    }

    private func receive(_ count:Int) throws -> Data {
        guard count>=0 && count<=1920*1080*4 else {throw MonitorError("预览数据长度异常")}
        var value=Data(count:count)
        let complete=value.withUnsafeMutableBytes { (buffer:UnsafeMutableRawBufferPointer) -> Bool in
            var cursor=0
            while cursor<count {
                let n=Darwin.read(output.fileDescriptor,buffer.baseAddress!.advanced(by:cursor),count-cursor)
                if n<0 && errno==EINTR {continue}
                if n<=0 {return false}
                cursor+=n
            }
            return true
        }
        guard complete else {
            let log=(try? String(contentsOf:diagnostic,encoding:.utf8)) ?? ""
            throw MonitorError(log.isEmpty ? "预览进程已退出" : String(log.suffix(350)))
        }
        return value
    }

    func request(_ line:String,pixelBytes:Int=0,_ completion:@escaping (Result<PipePacket,Error>)->Void) {
        queue.async { [self] in
            guard !closed else {return}
            let result=Result<PipePacket,Error> {
                let slot=pixelBytes>0 ? pixels?.take() : nil
                var leased=false
                defer {if let slot,!leased {pixels?.release(slot)}}
                let command=slot.map{line+" "+String($0)} ?? line
                try input.write(contentsOf:Data((command+"\n").utf8))
                let header=try receive(4)
                let n=Int(header.withUnsafeBytes{$0.loadUnaligned(as:Int32.self).littleEndian})
                if let slot,let pixels,n==0 && pixelBytes==pixels.size {
                    leased=true
                    return pixels.lease(slot,pixelBytes)
                }
                let data=try receive(abs(n))
                if n<0 {throw MonitorError(String(decoding:data,as:UTF8.self))}
                return PipePacket(data:data)
            }
            RunLoop.main.perform(inModes:[.common]) {completion(result)}
        }
    }

    func close() {
        queue.async { [self] in
            guard !closed else {return}
            closed=true
            try? input.close()
            // EOF makes the helper close the media decoder and unpacked ADX.
            task.waitUntilExit()
            try? output.close()
            try? FileManager.default.removeItem(at:diagnostic)
        }
    }
}

private final class MonitorAudio {
    let engine=AVAudioEngine()
    let node=AVAudioPlayerNode()
    private var idle:DispatchWorkItem?
    let format=AVAudioFormat(standardFormatWithSampleRate:48000,channels:2)!
    init(){
        engine.attach(node)
        engine.connect(node,to:engine.mainMixerNode,format:format)
    }
    var played:Int {
        guard let last=node.lastRenderTime,let now=node.playerTime(forNodeTime:last),now.sampleRate>0 else {return 0}
        // Audio callbacks advance in chunks. Interpolate the sample clock at
        // the current host time so a 120 Hz display gets distinct timestamps.
        let delta=last.isHostTimeValid ? CACurrentMediaTime()-AVAudioTime.seconds(forHostTime:last.hostTime) : 0
        let seconds=Double(now.sampleTime)/now.sampleRate+min(0.04,max(-0.04,delta))
        return max(0,Int(seconds*48000))
    }
    func enqueue(_ data:Data) throws -> Int {
        let n=data.count/8
        guard n>0 && n<=16384 && data.count==n*8,
              let buffer=AVAudioPCMBuffer(pcmFormat:format,frameCapacity:AVAudioFrameCount(n)),
              let channels=buffer.floatChannelData else {throw MonitorError("实时音轨数据异常")}
        buffer.frameLength=AVAudioFrameCount(n)
        data.withUnsafeBytes { raw in
            for c in 0..<2 {memcpy(channels[c],raw.baseAddress!.advanced(by:c*n*4),n*4)}
        }
        node.scheduleBuffer(buffer)
        return n
    }
    func start() throws {
        idle?.cancel()
        if !engine.isRunning {try engine.start()}
        node.play()
    }
    // Keep the device warm through short seeks and pauses. The player itself
    // stops immediately, independent of the system's output volume.
    private func suspendWhenIdle(){
        idle?.cancel()
        guard engine.isRunning else {return}
        let item=DispatchWorkItem { [weak self] in
            guard let self,!self.node.isPlaying else {return}
            self.engine.pause()
        }
        idle=item
        DispatchQueue.main.asyncAfter(deadline:.now()+4,execute:item)
    }
    func pause(){node.pause();suspendWhenIdle()}
    func reset(){node.stop();suspendWhenIdle()}
    deinit {node.stop();engine.stop()}
}

// Display callbacks can arrive late and then early on the next refresh.
// Confirm a one-frame correction twice, but catch up immediately after
// a larger stall. The audio position itself is never filtered.
struct PreviewFrameClock {
    private var previous:Int
    private var pending=0
    init(after index:Int = -1){previous=index}

    mutating func advance(to ideal:Double)->Int {
        let expected=previous+1
        let error=ideal-Double(expected)
        let correction=abs(error)<0.94 ? 0 : (error>0 ? 1 : -1)
        if abs(error)>=1.5 || (correction != 0 && correction==pending) {
            previous=max(previous,Int(ideal.rounded()))
            pending=0
        } else {
            previous=expected
            pending=correction
        }
        return previous
    }
}

// Keep the device clock monotonic. Both the next video frame and the
// playhead wrap at the same PCM sample, including after a mid-loop seek.
struct LoopClock {
    let lower:Double
    let period:Int
    let first:Int
    init(lower:Double,from:Double,to:Double,rate:Double){
        self.lower=lower
        period=max(1,Int(((to-lower)*48000/rate).rounded(.toNearestOrEven)))
        first=max(1,Int(((to-from)*48000/rate).rounded(.toNearestOrEven)))
    }
    func time(sample:Int,from:Double,rate:Double)->Double {
        if sample<first {return from+Double(sample)*rate/48000}
        return lower+Double((sample-first)%period)*rate/48000
    }
}

final class LivePreview {
    var onFrame:((MonitorFrame)->Void)?
    var onTime:((Double)->Void)?
    var onEnd:(()->Void)?
    var onFailure:((String)->Void)?
    var muted=false {didSet{audio?.node.volume=muted ? 0:1}}
    private let pipe:FramePipe
    private let makeWorker:(PreviewSource)throws->FramePipe
    private var source:PreviewSource?
    private var density=PreviewDensity()
    private var workerGoal=1
    private var warming=[FramePipe]()
    private var retire:DispatchWorkItem?
    private let fullHeight:Int
    private var workers=[FramePipe]()
    private var occupied=Set<Int>()
    private var ready=[Int:MonitorFrame]()
    private var requested=0,lastShown = -1
    private var nextWorker=0
    private var frameClock=PreviewFrameClock()
    private var lastUI=0.0
    private let fps:Int
    private weak var surface:MonitorSurface?
    private var refresh:NSObject?
    private var targetFPS:Int {min(fps,surface?.screenFPS ?? 60)}
    private var cadence=60
    private var occluded=false
    private var primingSince:CFTimeInterval?
    private var audio:MonitorAudio?
    private var timer:Timer?
    private var serial=0
    private var frameRevision=0
    private var rendering=false
    private var latest:(Double,Int)?
    private var loadingAudio=false
    private var active=false
    private var closed=false
    private var base=0.0,limit=0.0,rate=1.0
    private var excerpt=false
    var practiceView=false
    private var loop:LoopClock?
    private var hidden=0
    private var pinkStarHeads=false
    private var noteRate:Double
    private var slideDelay:Double
    private var scheduled=0,position=0
    private var exhausted=false

    init(home:URL,temp:URL,arguments:[String],height:Int,fps:Int,surface:MonitorSurface,
         noteRate:Double=1,slideDelay:Double=0) throws {
        self.surface=surface
        self.fps=fps
        self.noteRate=noteRate
        self.slideDelay=slideDelay
        fullHeight=height
        pipe=try FramePipe(home:home,temp:temp,arguments:arguments,height:height)
        workers=[pipe]
        makeWorker={source in
            try FramePipe(home:home,temp:temp,arguments:arguments,height:height,source:source)
        }
    }
    func inspect(_ loaded:@escaping (Data)throws->Void){
        pipe.request("info"){[weak self] result in
            guard let self,!self.closed else {return}
            do {
                let data=try result.get().data
                let source=try JSONDecoder().decode(PreviewSource.self,from:data)
                if source.renderer != "external" {self.source=source}
                try loaded(data)
            } catch {self.failure(error.localizedDescription)}
        }
    }
    private func updateDensity(){
        guard let source else {return}
        let heads=hidden==0 ? source.preview_heads :
            zip(source.preview_heads,source.preview_kinds).compactMap{time,kind in
                hidden & kind == 0 ? time : nil
            }
        density=PreviewDensity(heads:heads,approach:source.approach_seconds*noteRate,height:fullHeight)
    }
    private func workerCount(at time:Double,speed:Double,fps:Int)->Int {
        guard source != nil else {return 1}
        let extra=fps>=60 && density.isBusy(at:time,speed:speed)
        return (fps>60 ? 2 : 1)+(extra ? 1 : 0)
    }
    // Never put a cold helper on the display deadline. The first worker can
    // keep drawing while another one loads its skin and warms the renderer.
    private func prepareWorkers(at seconds:Double,speed:Double,fps:Int?=nil){
        retire?.cancel()
        guard let source else {return}
        let count=workerCount(at:seconds,speed:speed,fps:fps ?? targetFPS)
        workerGoal=count
        if workers.count+warming.count>count {
            // Wait out quick lock/unlock changes. Existing pipe requests
            // finish in order even if their worker is no longer scheduled.
            let item=DispatchWorkItem { [weak self] in
                guard let self,self.active else {return}
                self.releaseWorkers(keeping:count)
            }
            retire=item
            DispatchQueue.main.asyncAfter(deadline:.now()+2,execute:item)
        }
        let height=fullHeight
        while workers.count+warming.count<count {
            guard let worker=try? makeWorker(source) else {break}
            warming.append(worker)
            worker.request(frameCommand(seconds,height),pixelBytes:height*(height*16/9)*4){[weak self,weak worker] result in
                guard let self,!self.closed,let worker,
                      let index=self.warming.firstIndex(where:{$0===worker}) else {return}
                self.warming.remove(at:index)
                if case .success=result {self.workers.append(worker)}
                else {worker.close()}
                self.finishPriming()
            }
        }
    }
    private func releaseWorkers(keeping count:Int=1){
        retire?.cancel()
        while workers.count+warming.count>count,let worker=warming.popLast() {worker.close()}
        while workers.count>count {workers.removeLast().close()}
        nextWorker%=workers.count
    }
    func trimIdle(){
        guard !closed,!active else {return}
        releaseWorkers()
        if scheduled>0 || loadingAudio {
            serial+=1
            scheduled=0;loadingAudio=false
            audio?.reset()
        }
        pipe.request("stop"){_ in}
    }
    private func retireWhenIdle(){
        retire?.cancel()
        guard !active else {return}
        let item=DispatchWorkItem { [weak self] in self?.trimIdle() }
        retire=item
        DispatchQueue.main.asyncAfter(deadline:.now()+10,execute:item)
    }
    func firstFrame(at seconds:Double,noteRate:Double,slideDelay:Double,hidden:Int=0,pinkStarHeads:Bool=false){
        self.hidden=hidden
        self.pinkStarHeads=pinkStarHeads
        self.noteRate=noteRate
        self.slideDelay=slideDelay
        updateDensity()
        prepareWorkers(at:seconds,speed:rate)
        retireWhenIdle()
        seek(seconds)
    }
    func close(){
        guard !closed else {return}
        closed=true
        serial+=1
        active=false
        stopClock()
        audio?.reset()
        releaseWorkers()
        pipe.close()
    }
    deinit {close()}

    private func failure(_ message:String){
        close()
        onFailure?(message)
    }
    private func frameCommand(_ time:Double,_ height:Int)->String {
        let action=practiceView ? "cutframe":"frame"
        return "\(action) \(time) \(height) \(noteRate) \(slideDelay) v=\(hidden) pink=\(pinkStarHeads ? 1 : 0)"
    }
    func updateAppearance(hidden mask:Int,pinkStarHeads:Bool,at time:Double){
        guard !closed,hidden != mask || self.pinkStarHeads != pinkStarHeads else {return}
        self.pinkStarHeads=pinkStarHeads
        if hidden != mask {
            hidden=mask
            updateDensity()
        }
        if !active || (timer==nil && primingSince==nil) {seek(time)}
    }
    func updateMotion(noteRate:Double,slideDelay:Double,at time:Double) {
        guard !closed,noteRate != self.noteRate || slideDelay != self.slideDelay else {return}
        let changedRate=noteRate != self.noteRate
        self.noteRate=noteRate
        self.slideDelay=slideDelay
        if changedRate {
            updateDensity()
            if active {prepareWorkers(at:time,speed:rate)}
        }
        // Frames are numbered in submit order. While playing, let the short
        // lookahead drain. Every new request carries the updated settings, and
        // a late completion can never replace a newer frame. Flushing here
        // used to starve the display on every +/− press.
        if !active || (timer==nil && primingSince==nil) {seek(time)}
    }
    func seek(_ seconds:Double,precise:Bool=true){
        guard !closed else {return}
        frameRevision+=1
        let height=fullHeight
        if rendering {latest=(seconds,height)}
        else {draw(seconds,height)}
    }
    private func draw(_ seconds:Double,_ height:Int){
        rendering=true
        let revision=frameRevision
        pipe.request(frameCommand(seconds,height),pixelBytes:height*(height*16/9)*4) { [weak self] result in
            guard let self,!self.closed else {return}
            self.rendering=false
            do {
                let packet=try result.get()
                let width=height*16/9
                if revision==self.frameRevision {
                    guard packet.data.count==width*height*4 else {throw MonitorError("无法读取实时画面")}
                    self.onFrame?(MonitorFrame(rgba:packet.data,height:height,time:seconds,texture:packet.texture))
                }
                if let next=self.latest {
                    self.latest=nil
                    self.draw(next.0,next.1)
                }
            } catch {self.failure(error.localizedDescription)}
        }
    }

    private var chartTime:Double {
        loop?.time(sample:position,from:base,rate:rate) ?? min(limit,base+Double(position)*rate/48000)
    }
    func currentTime()->Double? {
        guard active else {return nil}
        clock()
        return chartTime
    }
    private func clock(){
        if let audio {position=min(scheduled,max(position,audio.played))}
    }
    private func fill(_ index:Int){
        let revision=frameRevision
        let h=fullHeight
        let horizon=index+(cadence>60 && workers.count>1 ? 7 : 4)
        requested=max(requested,index)
        let first=nextWorker
        for offset in workers.indices {
            let i=(first+offset)%workers.count
            if occupied.contains(i) {continue}
            if requested>horizon {break}
            // Prefer a worker with a free texture to transferring a full
            // frame over the pipe. Keep the raw fallback for an empty queue.
            if !ready.isEmpty && !workers[i].hasRoom {continue}
            let number=requested
            let at=loop?.time(sample:number*48000/cadence,from:base,rate:rate)
                ?? (base+Double(number)*rate/Double(cadence))
            if loop==nil && at>=limit {break}
            nextWorker=(i+1)%workers.count
            requested+=1
            occupied.insert(i)
            let bytes=h*(h*16/9)*4
            workers[i].request(frameCommand(at,h),pixelBytes:bytes){[weak self] result in
                guard let self,!self.closed else {return}
                self.occupied.remove(i)
                guard self.active,self.frameRevision==revision else {return}
                do {
                    let packet=try result.get()
                    guard packet.data.count==bytes else {throw MonitorError("实时画面尺寸不正确")}
                    if number>self.lastShown {
                        self.ready[number]=MonitorFrame(rgba:packet.data,height:h,time:at,texture:packet.texture)
                    }
                    self.finishPriming()
                    guard self.active,self.frameRevision==revision else {return}
                    self.fill(self.lastShown+1)
                } catch {self.failure(error.localizedDescription)}
            }
        }
    }

    private func tick(){
        guard active else {return}
        clock()
        if position>=scheduled && exhausted {
            active=false
            stopClock()
            audio?.reset()
            scheduled=0
            onTime?(limit)
            retireWhenIdle()
            seek(limit)
            onEnd?()
            return
        }
        let now=CACurrentMediaTime()
        let update=now-lastUI >= 1.0/20
        if update {
            lastUI=now
            onTime?(chartTime)
        }
        if !loadingAudio && !exhausted && scheduled-position<32000 {pull("next")}
        // A hidden layer can stop delivering display callbacks. Keep servicing
        // audio on the fallback timer, but never fill a queue of invisible frames.
        let hidden=surface?.occluded ?? false
        var resync=occluded != hidden
        // A window can move between 60 Hz and ProMotion displays during a song.
        if #available(macOS 14.0,*),update,!hidden,surface?.view?.window?.screen != nil {
            let hz=targetFPS
            if cadence != hz {cadence=hz;resync=true}
        }
        if resync {
            occluded=hidden
            frameRevision+=1
            ready.removeAll(keepingCapacity:true)
            syncFramesToAudio()
            if #available(macOS 14.0,*) {bindDisplay()}
            surface?.resetStatistics()
        }
        guard !hidden else {return}
        if update,workerCount(at:chartTime,speed:rate,fps:cadence) != workerGoal {
            prepareWorkers(at:chartTime,speed:rate,fps:cadence)
        }
        let ideal=Double(position)*Double(cadence)/48000
        let index=frameClock.advance(to:ideal)
        let due=ready[index] != nil ? index : ready.keys.lazy.filter{$0<index}.max()
        if let number=due,let pic=ready.removeValue(forKey:number) {
            if number>lastShown+1 {
                for stale in ready.keys.filter({$0<number}) {ready.removeValue(forKey:stale)}
            }
            lastShown=number
            onFrame?(pic)
        }
        fill(index)
    }
    private func stopClock(){
        timer?.invalidate();timer=nil
        primingSince=nil
        surface?.onViewChange=nil
        occluded=false
        if #available(macOS 14.0,*) {removeRefresh()}
        ready.removeAll()
        lastShown = -1
        requested=0
        frameRevision+=1
        latest=nil
    }
    @objc private func displayTick(){ tick() }
    @available(macOS 14.0,*)
    private func removeRefresh(){
        (refresh as? PreviewMetalLink)?.stop()
        (refresh as? CADisplayLink)?.invalidate()
        refresh=nil
    }
    @available(macOS 14.0,*)
    private func bindDisplay(){
        removeRefresh()
        guard !occluded else {return}
        if let link=surface?.view?.metalLink {
            link.start(fps:cadence){[weak self] in self?.tick()}
            refresh=link
        } else if let screen=surface?.view?.window?.screen ?? NSScreen.main {
            let link=screen.displayLink(target:self,selector:#selector(displayTick))
            let hz=Float(cadence)
            link.preferredFrameRateRange=CAFrameRateRange(minimum:hz,maximum:hz,preferred:hz)
            link.add(to:.main,forMode:.common)
            refresh=link
        }
    }
    private func syncFramesToAudio(){
        lastShown=Int(Double(position)*Double(cadence)/48000)-1
        frameClock=PreviewFrameClock(after:lastShown)
        requested=lastShown+1
    }
    private func startClock() throws {
        stopClock()
        cadence=targetFPS
        syncFramesToAudio()
        // On a cold start measure the first three frames while audio is
        // queued. Light passages can start immediately. Dense ones get a
        // short head start so a loading helper cannot stall the first chord.
        if !warming.isEmpty, surface?.occluded != true, limit-chartTime>3*rate/Double(cadence) {
            primingSince=CACurrentMediaTime()
            let revision=frameRevision
            fill(requested)
            DispatchQueue.main.asyncAfter(deadline:.now()+0.45){[weak self] in
                guard let self,self.frameRevision==revision else {return}
                self.finishPriming(force:true)
            }
            return
        }
        try runClock()
    }
    private func finishPriming(force:Bool=false) {
        guard let start=primingSince,active,!closed else {return}
        let onTime=ready.count>=3 && CACurrentMediaTime()-start<=Double(ready.count)/Double(cadence)
        guard force || warming.isEmpty || onTime else {return}
        primingSince=nil
        do {try runClock()} catch {failure(error.localizedDescription)}
    }
    private func runClock() throws {
        try audio?.start()
        if #available(macOS 14.0,*),NSScreen.main != nil {
            // The full-screen view gets a different CAMetalLayer. Rebind
            // without interrupting audio or flushing the lookahead queue.
            surface?.onViewChange={ [weak self] in self?.bindDisplay() }
            bindDisplay()
            // Keep audio buffered even when display callbacks are suspended.
            let fallback=Timer(timeInterval:0.1,repeats:true){[weak self] _ in
                guard let self else {return}
                if CACurrentMediaTime()-self.lastUI>0.09 {self.tick()}
            }
            timer=fallback
        } else {
            let t=Timer(timeInterval:1.0/Double(cadence),repeats:true){[weak self] _ in self?.tick()}
            timer=t
        }
        if let timer {RunLoop.main.add(timer,forMode:.common)}
        tick()
    }
    private func pull(_ command:String){
        let token=serial
        loadingAudio=true
        pipe.request(command){ [weak self] result in
            guard let self,!self.closed,token==self.serial else {return}
            self.loadingAudio=false
            do {
                let data=try result.get().data
                if data.isEmpty {
                    self.exhausted=true
                    if self.scheduled==0 {throw MonitorError("没有可播放的音频")}
                    return
                }
                guard let audio=self.audio else {return}
                let starting=self.scheduled==0 || (self.loop != nil && self.timer==nil && self.primingSince==nil)
                self.scheduled += try audio.enqueue(data)
                // A seek very close to the end of the loop can leave only a
                // few samples before the next decoder starts at the beginning.
                if self.loop != nil && self.scheduled<8192 {
                    self.pull("next")
                } else if starting && self.active {try self.startClock()}
            } catch {self.failure("实时播放失败 · "+error.localizedDescription)}
        }
    }
    func play(from:Double,to:Double,speed:Double,deferAudio:Bool=false,loopStart:Double?=nil,excerpt:Bool=false){
        guard !closed,from<to else {return}
        prepareWorkers(at:from,speed:speed)
        if audio==nil {audio=MonitorAudio()}
        audio?.node.volume=muted ? 0:1
        if !active && scheduled>position && abs(chartTime-from)<0.00001 && rate==speed && limit==to &&
            loop?.lower==loopStart && self.excerpt==excerpt {
            active=true
            do {try startClock()} catch {failure(error.localizedDescription)}
            return
        }
        serial+=1
        stopClock()
        audio?.reset()
        base=from;limit=to;rate=speed
        self.excerpt=excerpt
        loop=loopStart.map{LoopClock(lower:$0,from:from,to:to,rate:speed)}
        scheduled=0;position=0;exhausted=false
        active=true
        seek(from,precise:false)
        let action=excerpt ? "excerpt" : "play"
        let command=loopStart.map{"loop \(from) \(to) \(speed) \($0)"} ?? "\(action) \(from) \(to) \(speed)"
        if deferAudio {
            // Coalesce held-key repeats before opening a new music decoder.
            // The requested frame and the position label still update immediately.
            let token=serial
            DispatchQueue.main.asyncAfter(deadline:.now()+0.08) { [weak self] in
                guard let self,self.active,!self.closed,self.serial==token else {return}
                self.pull(command)
            }
        } else {pull(command)}
    }
    func pause(redraw:Bool=true) {
        guard active else {return}
        clock()
        stopClock()
        active=false
        audio?.pause()
        onTime?(chartTime)
        retireWhenIdle()
        if redraw {seek(chartTime)}
    }
}
