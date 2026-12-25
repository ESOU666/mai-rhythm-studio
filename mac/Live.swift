import AppKit
import AVFoundation

private struct MonitorError: LocalizedError {
    let message:String
    init(_ text:String){message=text}
    var errorDescription:String? {message}
}

// The renderer writes to a free slot. The backing storage remains pinned
// until all consumers of the frame release it, including the display queue.
// The helper removes the POSIX name immediately after mapping.
private final class PixelSlot {
    let name="/mrs_"+UUID().uuidString.prefix(21)
    let ptr:UnsafeMutableRawPointer
    static let size=1920*1080*4
    static let count=6
    let length=size*count
    private let lock=NSLock()
    private var available=Array(0..<count)
    func take()->Int? {
        lock.lock();defer {lock.unlock()}
        return available.popLast()
    }
    func release(_ i:Int){
        lock.lock();available.append(i);lock.unlock()
    }
    func lease(_ i:Int,_ n:Int)->Data {
        Data(bytesNoCopy:ptr.advanced(by:i*Self.size), count:n, deallocator:.custom{[self] _,_ in release(i)})
    }
    init?(){
        let fd=mai_create_shm(name)
        guard fd>=0 else {return nil}
        defer {Darwin.close(fd)}
        guard ftruncate(fd,off_t(length))==0,
              let mapped=mmap(nil,length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0),mapped != MAP_FAILED else {
            shm_unlink(name);return nil
        }
        ptr=mapped
    }
    deinit {munmap(ptr,length);shm_unlink(name)}
}

// All pipe I/O is serialized off the main thread. A reply is a signed byte
// count followed by uncompressed pixels, planar PCM, or UTF-8 diagnostics.
private final class FramePipe {
    private let task=Process()
    private let pixels=PixelSlot()
    private let queue=DispatchQueue(label:"local.mairhythm.frames",qos:.userInteractive)
    private let input:FileHandle
    private let output:FileHandle
    private let diagnostic:URL
    private var closed=false

    init(home:URL,temp:URL,arguments:[String]) throws {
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

    func request(_ line:String,pixelBytes:Int=0,_ completion:@escaping (Result<Data,Error>)->Void) {
        queue.async { [self] in
            guard !closed else {return}
            let result=Result<Data,Error> {
                let slot=pixelBytes>0 ? pixels?.take() : nil
                let command=slot.map{line+" "+String($0)} ?? line
                try input.write(contentsOf:Data((command+"\n").utf8))
                let header=try receive(4)
                let n=Int(header.withUnsafeBytes{$0.loadUnaligned(as:Int32.self).littleEndian})
                if let slot,let pixels {
                    if n==0 && pixelBytes<=PixelSlot.size {return pixels.lease(slot,pixelBytes)}
                    pixels.release(slot)
                }
                let data=try receive(abs(n))
                if n<0 {throw MonitorError(String(decoding:data,as:UTF8.self))}
                return data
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

final class LivePreview {
    var onFrame:((MonitorFrame)->Void)?
    var onTime:((Double)->Void)?
    var onEnd:(()->Void)?
    var onFailure:((String)->Void)?
    var muted=false {didSet{audio?.node.volume=muted ? 0:1}}
    private let pipe:FramePipe
    private let fullHeight:Int
    private var workers=[FramePipe]()
    private var occupied=Set<Int>()
    private var ready=[Int:MonitorFrame]()
    private var requested=0,lastShown = -1
    private var nextWorker=0
    private var frameClock=PreviewFrameClock()
    private var warm=false
    private var lastUI=0.0
    private let fps:Int
    private weak var surface:MonitorSurface?
    private var refresh:NSObject?
    private var targetFPS:Int {min(fps,surface?.screenFPS ?? 60)}
    private var cadence=60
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
    private var scheduled=0,position=0
    private var exhausted=false

    init(home:URL,temp:URL,arguments:[String],height:Int,fps:Int,surface:MonitorSurface) throws {
        self.surface=surface
        self.fps=fps
        fullHeight=height
        pipe=try FramePipe(home:home,temp:temp,arguments:arguments)
        workers=[pipe]
        let count=fps>60 && surface.screenFPS>60 ? 3 : (fps>=60 ? 2 : 1)
        if !arguments.contains("--preview"){
            for _ in 1..<count {
                if let more=try? FramePipe(home:home,temp:temp,arguments:arguments) {workers.append(more)}
            }
        }
    }
    func close(){
        guard !closed else {return}
        closed=true
        serial+=1
        active=false
        stopClock()
        audio?.reset()
        workers.forEach{$0.close()}
    }
    deinit {close()}

    private func failure(_ message:String){
        close()
        onFailure?(message)
    }
    func seek(_ seconds:Double,precise:Bool=true){
        guard !closed else {return}
        frameRevision+=1
        let height=fullHeight
        if !warm {
            warm=true
            for worker in workers.dropFirst() {
                worker.request("frame \(seconds) \(height)",pixelBytes:height*(height*16/9)*4){ _ in }
            }
        }
        if rendering {latest=(seconds,height)}
        else {draw(seconds,height)}
    }
    private func draw(_ seconds:Double,_ height:Int){
        rendering=true
        let revision=frameRevision
        pipe.request("frame \(seconds) \(height)",pixelBytes:height*(height*16/9)*4) { [weak self] result in
            guard let self,!self.closed else {return}
            self.rendering=false
            do {
                let data=try result.get()
                let width=height*16/9
                if revision==self.frameRevision {
                    guard data.count==width*height*4 else {throw MonitorError("无法读取实时画面")}
                    self.onFrame?(MonitorFrame(rgba:data,height:height,time:seconds))
                }
                if let next=self.latest {
                    self.latest=nil
                    self.draw(next.0,next.1)
                }
            } catch {self.failure(error.localizedDescription)}
        }
    }

    private var chartTime:Double {min(limit,base+Double(position)*rate/48000)}
    private func clock(){
        if let audio {position=min(scheduled,max(position,audio.played))}
    }
    private func fill(_ index:Int){
        let revision=frameRevision
        let h=fullHeight
        let horizon=index+(cadence>60 ? 7 : 4)
        requested=max(requested,index)
        let first=nextWorker
        for offset in workers.indices {
            let i=(first+offset)%workers.count
            if occupied.contains(i) {continue}
            if requested>horizon {break}
            let number=requested
            let at=base+Double(number)*rate/Double(cadence)
            if at>=limit {break}
            nextWorker=(i+1)%workers.count
            requested+=1
            occupied.insert(i)
            let bytes=h*(h*16/9)*4
            workers[i].request("frame \(at) \(h)",pixelBytes:bytes){[weak self] result in
                guard let self,!self.closed else {return}
                self.occupied.remove(i)
                guard self.active,self.frameRevision==revision else {return}
                do {
                    let data=try result.get()
                    guard data.count==bytes else {throw MonitorError("实时画面尺寸不正确")}
                    if number>self.lastShown {
                        self.ready[number]=MonitorFrame(rgba:data,height:h,time:at)
                    }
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
            seek(limit)
            onEnd?()
            return
        }
        let now=CACurrentMediaTime()
        if now-lastUI >= 1.0/20 {
            lastUI=now
            onTime?(chartTime)
        }
        let ideal=Double(position)*Double(cadence)/48000
        let index=frameClock.advance(to:ideal)
        if let number=ready.keys.filter({$0<=index}).max(),let pic=ready[number] {
            lastShown=number
            ready=ready.filter{$0.key>number}
            onFrame?(pic)
        }
        if !loadingAudio && !exhausted && scheduled-position<32000 {pull("next")}
        fill(index)
    }
    private func stopClock(){
        timer?.invalidate();timer=nil
        if #available(macOS 14.0,*) { (refresh as? CADisplayLink)?.invalidate() }
        refresh=nil
        ready.removeAll()
        lastShown = -1
        requested=0
        frameRevision+=1
        latest=nil
    }
    @objc private func displayTick(){ tick() }
    private func startClock() throws {
        stopClock()
        cadence=targetFPS
        lastShown=Int(Double(position)*Double(cadence)/48000)-1
        frameClock=PreviewFrameClock(after:lastShown)
        requested=lastShown+1
        try audio?.start()
        if #available(macOS 14.0,*),let screen=surface?.view?.window?.screen ?? NSScreen.main {
            let link=screen.displayLink(target:self,selector:#selector(displayTick))
            let hz=Float(cadence)
            link.preferredFrameRateRange=CAFrameRateRange(minimum:hz,maximum:hz,preferred:hz)
            link.add(to:.main,forMode:.common)
            refresh=link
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
                let data=try result.get()
                if data.isEmpty {
                    self.exhausted=true
                    if self.scheduled==0 {throw MonitorError("没有可播放的音频")}
                    return
                }
                guard let audio=self.audio else {return}
                let first=self.scheduled==0
                self.scheduled += try audio.enqueue(data)
                if first && self.active {try self.startClock()}
            } catch {self.failure("实时播放失败 · "+error.localizedDescription)}
        }
    }
    func play(from:Double,to:Double,speed:Double,deferAudio:Bool=false){
        guard !closed,from<to else {return}
        if audio==nil {audio=MonitorAudio()}
        audio?.node.volume=muted ? 0:1
        if !active && scheduled>position && abs(chartTime-from)<0.00001 && rate==speed && limit==to {
            active=true
            do {try startClock()} catch {failure(error.localizedDescription)}
            return
        }
        serial+=1
        stopClock()
        audio?.reset()
        base=from;limit=to;rate=speed
        scheduled=0;position=0;exhausted=false
        active=true
        seek(from,precise:false)
        let command="play \(from) \(to) \(speed)"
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
        if redraw {seek(chartTime)}
    }
}
