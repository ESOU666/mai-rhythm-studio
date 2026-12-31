import SwiftUI
import AppKit
import AVKit
import AVFoundation
import UniformTypeIdentifiers

private let home = Bundle.main.resourceURL!.appendingPathComponent("Engine")
let accent = Color(red: 0.38, green: 0.92, blue: 0.79)
let surface = Color(red: 0.097, green: 0.104, blue: 0.137)
private let deepest = Color(red: 0.056, green: 0.061, blue: 0.081)
let quiet = Color(red: 0.67, green: 0.71, blue: 0.79)
func displayTime(_ t: Double) -> String {
    let ms = Int(max(0,t)*1000+0.5)
    return String(format: "%02d:%02d.%03d",ms/60000,ms/1000%60,ms%1000)
}

private func transportTime(_ t:Double)->String {
    t < -0.0005 ? "−"+displayTime(-t) : displayTime(t)
}

private func chartTime(_ value:String) -> Double? {
    let s=value.trimmingCharacters(in:.whitespacesAndNewlines)
        .replacingOccurrences(of:"：",with:":").replacingOccurrences(of:",",with:".")
    let parts=s.components(separatedBy:":")
    if parts.count==1,let t=Double(s),t.isFinite,t>=0 {return t}
    guard parts.count==2,let minutes=Int(parts[0]),minutes>=0,
          let seconds=Double(parts[1]),seconds>=0,seconds<60 else {return nil}
    return Double(minutes)*60+seconds
}

private func openFile(_ prompt: String, extensions: [String], folders: Bool = false, directory:URL?=nil) -> URL? {
    let panel = NSOpenPanel()
    panel.prompt = prompt
    panel.canChooseDirectories = folders
    panel.canChooseFiles = !extensions.isEmpty
    if let directory,FileManager.default.fileExists(atPath:directory.path) {panel.directoryURL=directory}
    if !extensions.isEmpty {
        panel.allowedContentTypes = extensions.compactMap { UTType(filenameExtension: $0) }
    }
    return panel.runModal() == .OK ? panel.url : nil
}

struct Summary: Decodable {
    var slot:Int
    struct Counts: Decodable { var total:Int; var tap:Int; var hold:Int; var slide:Int; var touch:Int; var brk:Int }
    var title: String
    var segments: Int
    var progress_seconds: Double
    var film_seconds: Double
    var clock_count:Int
    var clock_source:String
    var clock_bpm:Double
    var pre_roll_seconds:Double
    var metadata: [String:String]
    var counts: Counts
    struct Score:Decodable {
        let tap_great,break_50,break_100,sss_plus:Double?
        let whole_greats:Int?
    }
    var score_details:Score
    var warnings: [String]
    var mix: String
    var tap_speed: Double
    var touch_speed: Double
    var lane_speed: Double
    var slide_delay: Double
    var slide_offset: Double
    var samples: [String:String]
    var skin: String
    var skin_overrides: [String:String]
    var missing_skin_slots: [String]
    var missing_sound_slots: [String]?
    var renderer: String
    var needsSkin:Bool {renderer != "external" && (skin.isEmpty || !missing_skin_slots.isEmpty)}
    var needsSounds:Bool {missing_sound_slots?.isEmpty==false}
    var ready:Bool {!needsSkin && !needsSounds}
}

private struct Failure: LocalizedError {
    var reason:String
    var errorDescription:String? { reason }
}

// Only the transport bar needs the playhead's 20 Hz UI updates. The audio
// clock keeps running when the bar is hidden in full-screen preview.
final class PreviewPlayhead:ObservableObject {
    @Published private(set) var displayed=0.0
    var visible=true {
        didSet { if visible {displayed=seconds} }
    }
    var seconds=0.0 {
        didSet { if visible {displayed=seconds} }
    }
}

final class StudioModel: ObservableObject {
    @Published var library=ResourceLibrary(root:ResourceLibrary.locate(app:Bundle.main.bundleURL))
    @Published var catalog=SongCatalog()
    @Published var libraryError=""
    private let watcher=LibraryWatcher()
    private let scanner=DispatchQueue(label:"local.mairhythm.catalog",qos:.utility)
    private var generation=0
    var currentSounds:URL? { sounds ?? library.sounds }
    var currentSkin:URL? { skin ?? library.skin }
    @Published var source:URL?
    @Published var audio:URL?
    @Published var art:URL?
    @Published var clip:URL?
    @Published var marks:URL?
    @Published var sounds:URL?
    @Published var skin:URL?
    @Published var layout = "rhythm"
    @Published var answerVolume = 1.0
    @Published var difficulty=5
    private var autoDifficulty=false
    @Published var rate=120
    @Published var exportSpeedText="1.00"
    @Published var keepNoteSpeed=false {
        didSet {if oldValue != keepNoteSpeed {refreshMotion()}}
    }
    @Published var isExcerpt=false {
        didSet {live?.practiceView=practiceView}
    }
    @Published var practice=PracticeLoop() {
        didSet {live?.practiceView=practiceView}
    }
    @Published var hiddenElements=0
    @Published var pinkStarHeads=false {
        didSet {
            guard pinkStarHeads != oldValue else {return}
            preferences.set(pinkStarHeads,forKey:"studio.pinkStarHeads")
            refreshAppearance()
        }
    }
    private func refreshAppearance(){
        guard !externalPreview else {return}
        live?.updateAppearance(hidden:hiddenElements,pinkStarHeads:pinkStarHeads,at:time)
    }
    var filters:[ChartElement] {
        ChartElement.allCases.filter{hiddenElements & $0.rawValue != 0}
    }
    func setHidden(_ mask:Int) {
        guard !busy,!externalPreview,source != nil else {return}
        hiddenElements=mask & ChartElement.allMask
        refreshAppearance()
    }
    @Published var rangeStart="00:00.000"
    @Published var rangeEnd=""
    func resetRange() {
        rangeStart="00:00.000"
        rangeEnd=displayTime(info?.progress_seconds ?? 0)
    }
    var selectedRange:Range<Double>? {
        guard isExcerpt,let info,let lo=chartTime(rangeStart),let hi=chartTime(rangeEnd),
              hi<=info.progress_seconds+0.000501 else {return nil}
        let end=min(hi,info.progress_seconds)
        guard end-lo >= 0.01-1e-9 else {return nil}
        return lo..<end
    }
    var rangeWarning:String? {
        guard isExcerpt,info != nil,selectedRange==nil else {return nil}
        guard let a=chartTime(rangeStart),let b=chartTime(rangeEnd) else {return "请输入分:秒.毫秒或秒数"}
        if b-a<0.01-1e-9 {return "终点需比起点晚至少 0.01 秒"}
        return "时间超出原谱进度条范围"
    }
    var exportSpeed:Double? {
        let input=exportSpeedText.trimmingCharacters(in:.whitespacesAndNewlines)
            .replacingOccurrences(of:",",with:".").replacingOccurrences(of:"×",with:"")
        guard let value=Double(input),value.isFinite,(0.25...4.0).contains(value) else {return nil}
        return value
    }
    var estimatedDuration:String? {
        guard let speed=exportSpeed,let info else {return nil}
        guard rangeWarning==nil else {return nil}
        let seconds=selectedRange.map{$0.upperBound-$0.lowerBound} ?? info.film_seconds
        return displayTime(ceil(seconds*Double(rate)/speed-1e-7)/Double(rate))
    }
    @Published var height=1080
    @Published var mode="auto"
    @Published var countIn="auto"
    @Published var clockCount:Int?
    @Published var noteScale=1.0
    @Published var laneScale=1.0
    @Published var tapSpeed:Double?
    @Published var touchSpeed:Double?
    @Published var laneSpeed:Double?
    @Published var slideDelay:Double?
    @Published var slideOffset:Double?
    @Published var hitVolume=1.0
    @Published var strict = true
    @Published var adjustment="0"
    @Published var skip="0"
    let playhead=PreviewPlayhead()
    var time:Double {
        get {playhead.seconds}
        set {playhead.seconds=newValue}
    }
    @Published var info:Summary?
    var externalPreview:Bool {clip != nil || info?.renderer=="external"}
    var activeNoteRate:Double {keepNoteSpeed && !externalPreview ? exportSpeed ?? 1 : 1}
    var activeSlideDelay:Double {externalPreview ? 0 : slideDelay ?? info?.slide_delay ?? 0}
    func refreshMotion(){
        live?.updateMotion(noteRate:activeNoteRate,slideDelay:activeSlideDelay,at:time)
    }
    let surface=MonitorSurface()
    @Published var hasFrame=false
    @Published private(set) var fullScreenPreview=false
    private weak var previewWindow:NSWindow?
    private var enteredFullScreen=false

    func toggleFullScreenPreview(){
        if fullScreenPreview {
            exitFullScreenPreview()
            return
        }
        guard hasFrame,!busy,!problem,player==nil,let window=surface.view?.window else {return}
        previewWindow=window
        enteredFullScreen = !window.styleMask.contains(.fullScreen)
        fullScreenPreview=true
        if enteredFullScreen {window.toggleFullScreen(nil)}
    }
    func exitFullScreenPreview(){
        guard fullScreenPreview else {return}
        fullScreenPreview=false
        if enteredFullScreen,let window=previewWindow,window.styleMask.contains(.fullScreen) {
            window.toggleFullScreen(nil)
        }
        previewWindow=nil
        enteredFullScreen=false
    }
    func windowLeftFullScreen(_ window:NSWindow) {
        guard previewWindow===window else {return}
        // Includes the green window button and the system full-screen shortcut.
        enteredFullScreen=false
        exitFullScreenPreview()
    }
    @Published var previewHeight=1080
    @Published var previewFPS=120
    @Published var measuredFPS:Int?
    private var resumeAfterLoad=false
    var monitorTitle:String {
        if playing,let measuredFPS {return "预览 \(previewHeight)p · \(measuredFPS) fps"}
        return "预览 \(previewHeight)p · 目标 \(min(previewFPS,surface.screenFPS)) fps"
    }
    func qualityChanged(){
        guard !busy else {return}
        resumeAfterLoad=playing
        pauseLive()
        requestFrame()
    }
    @Published var player:AVPlayer?
    @Published var movieLabel=""
    @Published var hasAlternate=false
    @Published var selectedAudio=0
    var audioGroup:AVMediaSelectionGroup?
    @Published var busy=false
    @Published var encoding=false
    @Published var progress:Double=0
    @Published var status="请选择曲库中的歌曲或导入谱面"
    @Published var problem=false
    @Published var lastFile:URL?
    let temp=FileManager.default.temporaryDirectory.appendingPathComponent("MaiStudio-"+UUID().uuidString)
    var process:Process?
    var cancelled=false
    var started=false

    private let engine:URL
    private let preferences:UserDefaults
    private var restoreNotice:String?
    init(engine:URL = home,preferences:UserDefaults = .standard) {
        self.engine=engine
        self.preferences=preferences
        pinkStarHeads=preferences.object(forKey:"studio.pinkStarHeads") as? Bool
            ?? preferences.bool(forKey:"studio.redStarHeads")
        try? FileManager.default.createDirectory(at:temp,withIntermediateDirectories:true)
    }

    func saveSession(){
        guard let source else {return}
        let snapshot=ChartSession(self,source:source,slot:autoDifficulty ? nil : difficulty,
                                  position:live?.currentTime() ?? time)
        if let data=try? JSONEncoder().encode(snapshot) {
            preferences.set(data,forKey:ChartSession.key)
        }
    }
    func restoreSession(){
        guard source==nil,!busy,let data=preferences.data(forKey:ChartSession.key) else {return}
        guard let saved=try? JSONDecoder().decode(ChartSession.self,from:data),
              saved.source.isFileURL,[720,1080].contains(saved.previewHeight),
              [30,60,120].contains(saved.previewFPS),[720,1080].contains(saved.height),
              [30,60,120].contains(saved.fps) else {
            preferences.removeObject(forKey:ChartSession.key)
            return
        }
        guard FileManager.default.isReadableFile(atPath:saved.source.path) else {
            status="找不到上次打开的谱面 · "+saved.source.lastPathComponent
            return
        }
        autoDifficulty=saved.slot==nil
        let missing=saved.apply(to:self)
        restoreNotice=missing.isEmpty ? "已恢复 · "+transportTime(time) :
            "以下资源已改为自动匹配 · "+missing.joined(separator:"、")
        analyze()
    }

    func refreshLibrary(reload:Bool=false) {
        generation+=1
        let ticket=generation, root=library.root
        watcher.observe(library) { [weak self] in self?.refreshLibrary() }
        scanner.async { [engine] in
            let result=Result { try SongCatalog.read(root:root,engine:engine) }
            DispatchQueue.main.async {
                guard self.generation==ticket else {return}
                let before=(self.currentSkin,self.currentSounds)
                self.library=ResourceLibrary(root:root)
                switch result {
                case .success(let list):self.catalog=list;self.libraryError=""
                case .failure(let error):self.libraryError=error.localizedDescription
                }
                let recovered=self.info?.ready==false && before != (self.currentSkin,self.currentSounds)
                if (reload || recovered) && !self.busy && self.source != nil {self.analyze()}
            }
        }
    }

    func chooseLibrary() {
        guard !busy else {return}
        pauseLive()
        let panel=NSOpenPanel()
        panel.title="设置资源目录"
        panel.prompt="使用此目录"
        panel.message="新建 simai-song-packs 或选择已有曲库根目录。将补齐 Songs、Skins/skin、sounds/sfx 和 Exports 四个目录，保留原有文件。"
        panel.canChooseDirectories=true
        panel.canChooseFiles=false
        panel.canCreateDirectories=true
        panel.directoryURL=ResourceLibrary.isDirectory(library.root) ? library.root : library.root.deletingLastPathComponent()
        guard panel.runModal() == .OK,let url=panel.url else {return}
        do {library=try ResourceLibrary.prepare(url)}
        catch {
            status="无法设置资源目录 · "+error.localizedDescription+"。请检查写入权限和同名文件。"
            return
        }
        catalog=SongCatalog()
        skin=nil;sounds=nil
        refreshLibrary()
        if source != nil {analyze()}
        else {status="已设置曲库 · "+library.root.path;reveal(library.root)}
    }

    func openLibraryFolder(_ url:URL) {
        if ResourceLibrary.isDirectory(url) {reveal(url)}
        else {chooseLibrary()}
    }

    func openGuide() {
        let guide=engine.deletingLastPathComponent().appendingPathComponent("RESOURCES.md")
        let workspace=NSWorkspace.shared
        guard FileManager.default.isReadableFile(atPath:guide.path) else {
            status="请查看项目根目录的 RESOURCES.md 下载与放置说明"
            return
        }
        if workspace.urlForApplication(toOpen:guide) != nil {
            reveal(guide)
        } else if let editor=workspace.urlForApplication(withBundleIdentifier:"com.apple.TextEdit") {
            workspace.open([guide],withApplicationAt:editor,configuration:NSWorkspace.OpenConfiguration())
        } else {
            workspace.activateFileViewerSelecting([guide])
        }
    }

    func reveal(_ url:URL) {
        if !FileManager.default.fileExists(atPath:url.path) || !NSWorkspace.shared.open(url) {
            status="找不到 "+url.path+"，请在「曲库与资源」中选择资源目录"
        }
    }

    func args(auto:Bool=false) -> [String] {
        guard let source else {return []}
        var a = [source.path,"-d",auto ? "auto" : String(difficulty),"--shift",adjustment,"--skip",skip,
                 "--mode",mode,"--height",String(height),"--fps",String(rate)]
        a += ["--layout", layout]
        if countIn != "auto" {a += ["--count-in",countIn]}
        if let clockCount {a += ["--clock-count",String(clockCount)]}
        if answerVolume != 1 { a += ["--answer-volume",String(answerVolume)] }
        if noteScale != 1 { a += ["--note-scale",String(noteScale)] }
        if laneScale != 1 { a += ["--lane-scale",String(laneScale)] }
        if let tapSpeed { a += ["--tap-speed",String(tapSpeed)] }
        if let touchSpeed { a += ["--touch-speed",String(touchSpeed)] }
        if let laneSpeed { a += ["--speed",String(laneSpeed)] }
        if info != nil && !externalPreview {
            if keepNoteSpeed {a += ["--keep-note-speed"]}
            if pinkStarHeads {a += ["--pink-star-heads"]}
            if let slideDelay {a += ["--slide-delay",String(slideDelay)]}
        }
        if let slideOffset { a += ["--slide-offset",String(slideOffset)] }
        if hitVolume != 1 { a += ["--hit-volume",String(hitVolume)] }
        for (flag, url) in [("--audio",audio),("--artwork",art),("--preview",clip),("--settings",marks),
                            ("--sounds",currentSounds),("--skin",currentSkin)] {
            if let url { a += [flag,url.path] }
        }
        if !strict { a += ["--compat"] }
        return a
    }

    func execute(_ arguments:[String], done:@escaping (String) throws -> Void) {
        let p=Process(), pipe=Pipe()
        let exe=URL(fileURLWithPath:"/usr/bin/python3")
        p.executableURL=exe
        p.currentDirectoryURL=engine
        p.arguments=["-s","-B","-u",engine.appendingPathComponent("make.py").path]+arguments
        p.standardOutput=pipe
        // Keep diagnostics out of JSON, including Python and decoder warnings.
        // A file also prevents unread stderr from filling a second pipe.
        let log=temp.appendingPathComponent(UUID().uuidString+".log")
        guard FileManager.default.createFile(atPath:log.path,contents:nil),
              let diagnostic=try? FileHandle(forWritingTo:log) else {
            fail("无法写入临时目录，请检查可用空间并重试。")
            return
        }
        defer {try? diagnostic.close()}
        p.standardError=diagnostic
        var env=ProcessInfo.processInfo.environment
        env["PYTHONIOENCODING"]="utf-8"
        env["PYTHONPATH"]=engine.appendingPathComponent("lib").path
        p.environment=env
        process=p
        problem=false
        busy=true
        cancelled=false
        do { try p.run() }
        catch {
            try? FileManager.default.removeItem(at:log)
            process=nil;fail("未能启动渲染环境。请先运行工程里的「准备环境.command」。");return
        }
        DispatchQueue.global(qos:.userInitiated).async {
            var output=Data()
            while true {
                let data=pipe.fileHandleForReading.availableData
                if data.isEmpty { break }
                output.append(data)
                let text=String(decoding:data,as:UTF8.self)
                if let percent=text.components(separatedBy:"编码 ").last?.split(separator:"%").first,
                   let value=Double(percent.trimmingCharacters(in:.whitespaces)) {
                    DispatchQueue.main.async { if self.process === p {self.progress=value/100} }
                }
            }
            p.waitUntilExit()
            let error=p.terminationStatus != 0 ? (try? String(contentsOf:log,encoding:.utf8)) : nil
            try? FileManager.default.removeItem(at:log)
            let message=error.flatMap{$0.isEmpty ? nil : $0} ?? String(decoding:output,as:UTF8.self)
            DispatchQueue.main.async {
                // Closing an in-flight import must not repopulate this or the next chart.
                guard self.process === p else {return}
                self.process=nil
                self.busy=false
                self.encoding=false
                if self.cancelled {
                    self.status="已取消本次生成"
                    self.progress=0
                } else if p.terminationStatus != 0 {
                    self.fail(String(message.suffix(420)))
                } else {
                    do { try done(message) }
                    catch { self.fail(error.localizedDescription) }
                }
            }
        }
    }

    func fail(_ message:String) {
        exitFullScreenPreview()
        busy=false
        encoding=false
        problem=true
        status=message
    }

    func closeMovie() {
        player?.pause()
        player?.replaceCurrentItem(with:nil)
        player=nil
        movieLabel=""
        audioGroup=nil
        hasAlternate=false
        selectedAudio=0
    }

    func showMovie(_ url:URL, name:String) {
        pauseLive()
        closeMovie()
        movieLabel=name
        status = "播放预览 · "+name
        let item=AVPlayerItem(url:url)
        player=AVPlayer(playerItem:item)
        Task { @MainActor [weak self, weak item] in
            guard let item, let group=try? await item.asset.loadMediaSelectionGroup(for:.audible),
                  let self, self.player?.currentItem === item, group.options.count==2 else {return}
            self.audioGroup=group
            self.hasAlternate=true
            self.switchAudio(0)
        }
    }

    func switchAudio(_ track:Int) {
        guard let item=player?.currentItem, let group=audioGroup, group.options.indices.contains(track) else {return}
        item.select(group.options[track],in:group)
        selectedAudio=track
        status = track==0 ? "播放音轨 · 原曲与击打提示" : "播放音轨 · 纯原曲"
    }

    func resetSpeed() {
        tapSpeed=nil;touchSpeed=nil;laneSpeed=nil;slideDelay=nil;slideOffset=nil
    }

    func volumeChanged(_ active: Bool) {
        guard !active else {return}
        analyze()
    }

    func editSong(_ song:SongCatalog.Song) {
        editChart(song.url)
    }

    func closeChart() {
        guard source != nil,!encoding else {return}
        preferences.removeObject(forKey:ChartSession.key)
        restoreNotice=nil
        practice=PracticeLoop()
        hiddenElements=0
        exitFullScreenPreview()
        let pending=process
        process=nil
        if pending?.isRunning == true {pending?.interrupt()}
        releaseLive()
        closeMovie()
        surface.clear()
        hasFrame=false;measuredFPS=nil;resumeAfterLoad=false
        source=nil;info=nil;audio=nil;art=nil;clip=nil;marks=nil;lastFile=nil
        time=0;difficulty=5;autoDifficulty=false;isExcerpt=false;repeatPlayback=false
        rangeStart="00:00.000";rangeEnd=""
        adjustment="0";skip="0";mode="auto";strict=true
        countIn="auto";clockCount=nil
        noteScale=1;laneScale=1
        resetSpeed()
        if exportSpeed == nil {exportSpeedText="1.00"}
        problem=false;busy=false;cancelled=false;progress=0
        status="请选择曲库中的歌曲或导入谱面"
    }

    func editChart(_ chart:URL) {
        guard !busy else {return}
        restoreNotice=nil
        practice=PracticeLoop()
        hiddenElements=0
        lastFile=nil
        source=chart
        audio=nil;art=nil;clip=nil;marks=nil
        time=0;adjustment="0";skip="0";mode="auto"
        countIn="auto";clockCount=nil
        noteScale=1;laneScale=1;strict=true
        resetSpeed()
        autoDifficulty=true
        isExcerpt=false;rangeEnd=""
        analyze()
    }

    func chooseChart() {
        pauseLive()
        guard let url=openFile("导入谱面",extensions:["txt","zip","adx"],folders:true,directory:library.songs) else {return}
        editChart(url.hasDirectoryPath ? url.appendingPathComponent("maidata.txt") : url)
    }

    func selectDifficulty(_ slot:Int) {
        guard !busy else {return}
        practice=PracticeLoop()
        autoDifficulty=false
        isExcerpt=false;rangeEnd=""
        difficulty=slot
        analyze()
    }

    func analyze() {
        guard source != nil,!busy else { return }
        hasFrame=false
        surface.clear()
        info=nil
        requestFrame()
    }

    private func loadPreview(_ data:Data,stream:LivePreview) throws {
        let summary=try JSONDecoder().decode(Summary.self,from:data)
        autoDifficulty=false
        difficulty=summary.slot
        info=summary
        practice.normalize(duration:summary.progress_seconds)
        let start=songStart
        time=time==0 ? start : min(max(start,time),summary.progress_seconds)
        if externalPreview {hiddenElements=0}
        if summary.needsSkin {
            releaseLive()
            hasFrame=false
            busy=false
            resumeAfterLoad=false
            status=summary.skin.isEmpty ? "选择皮肤后即可预览谱面" :
                "皮肤缺少 "+summary.missing_skin_slots.prefix(5).joined(separator:"、")
            return
        }
        status="正在载入实时预览"
        stream.practiceView=practiceView
        stream.firstFrame(at:time,noteRate:activeNoteRate,slideDelay:activeSlideDelay,hidden:hiddenElements,
                          pinkStarHeads:pinkStarHeads && !externalPreview)
    }

    func requestFrame() {
        guard source != nil,!busy else {return}
        releaseLive()
        closeMovie()
        if Double(adjustment)?.isFinite != true || Double(skip)?.isFinite != true {
            fail("偏移量需填写秒数，例如 0.035")
            return
        }
        busy=true
        problem=false
        status="正在检查谱面"
        openStream()
    }

    @Published var playing=false
    @Published var repeatPlayback=false
    @Published var muted=false {
        didSet { live?.muted=muted }
    }
    private var live:LivePreview?
    private var scrubbing=false
    private var resumeAfterSeek=false

    var canPlay:Bool {
        info != nil && !busy && !problem && exportSpeed != nil && (practice.active != nil || rangeWarning==nil) &&
        info?.ready==true && player==nil && live != nil
    }
    private var playbackRange:Range<Double>? {practice.active ?? selectedRange}
    private var practiceView:Bool {isExcerpt || practice.active != nil}
    private var songStart:Double {
        practiceView ? 0 : -(info?.pre_roll_seconds ?? 0)
    }
    func setExcerpt(_ on:Bool) {
        guard on != isExcerpt else {return}
        pauseLive()
        isExcerpt=on
        if on && rangeEnd.isEmpty {resetRange()}
        if time<=0 {time=songStart}
        live?.seek(time)
    }

    func setCountIn(_ position:String,beats:Int?){
        guard !busy else {return}
        countIn=position
        clockCount=beats
        if time<0 {time=0}
        analyze()
    }

    func markLoop(_ start:Bool){
        guard let info,!busy,!problem,player==nil else {return}
        let at=min(info.progress_seconds,live?.currentTime() ?? time)
        var next=practice
        if start {next.a=at} else {next.b=at}
        next.normalize(duration:info.progress_seconds)
        if next.a != nil && next.b != nil && next.range==nil {
            status="起点和终点至少间隔 0.01 秒"
            return
        }
        next.enabled=next.range != nil
        applyLoop(next)
    }
    func clearLoop(){applyLoop(PracticeLoop())}
    func toggleRepeat(){
        guard !busy,info != nil else {return}
        if practice.range != nil {
            var next=practice
            next.enabled.toggle()
            applyLoop(next)
        } else if practice.hasPoint {markLoop(practice.a==nil)}
        else {repeatPlayback.toggle()}
    }
    private func applyLoop(_ next:PracticeLoop) {
        guard !busy,practice != next else {return}
        let changed=practice.active != next.active
        let resume=playing && changed
        if resume {playing=false;live?.pause(redraw:false)}
        practice=next
        if next.hasPoint {repeatPlayback=false}
        if let range=next.active,!range.contains(time) {time=range.lowerBound}
        if resume {playLive()}
        else if changed && !playing {live?.seek(time)}
        if !next.hasPoint {status="已清除起止点"}
        else if next.range==nil {status=next.a != nil ? "按 ] 设置终点" : "按 [ 设置起点"}
        else if next.enabled,let r=next.range {
            status="区间循环 · "+String(format:"%.3f 秒",r.upperBound-r.lowerBound)
        } else {status="已关闭区间循环"}
    }
    func copyLoopToExcerpt(){
        guard let r=practice.range,!busy else {return}
        pauseLive()
        rangeStart=displayTime(r.lowerBound)
        rangeEnd=displayTime(r.upperBound)
        setExcerpt(true)
        status="已将循环区间设为导出片段"
    }
    func practiceKey(_ key:UInt16)->Bool {
        guard !busy,!scrubbing,info?.ready==true,player==nil,!problem else {return false}
        switch key {
        case 33:markLoop(true)     // [
        case 30:markLoop(false)    // ]
        case 37:toggleRepeat()     // L
        case 42:clearLoop()        // backslash
        default:return false
        }
        return true
    }
    func pauseLive(){
        guard playing else {return}
        playing=false
        live?.pause()
        status="已暂停 · "+transportTime(time)
    }
    private func releaseLive(){
        playing=false; scrubbing=false; resumeAfterSeek=false
        live?.close()
        live=nil
    }
    func playLive(deferAudio:Bool=false){
        guard canPlay,let info,let speed=exportSpeed,let live else {return}
        let interval=playbackRange ?? (songStart..<info.progress_seconds)
        if time<interval.lowerBound || time>=interval.upperBound-0.000001 {time=interval.lowerBound}
        refreshMotion()
        playing=true
        status="实时播放 · \(speed)×"
        measuredFPS=nil
        surface.resetStatistics()
        live.play(from:time,to:interval.upperBound,speed:speed,deferAudio:deferAudio,
                  loopStart:practice.active?.lowerBound,excerpt:isExcerpt)
    }
    func togglePlay(){
        surface.view?.focusPreview()
        if playing {pauseLive()} else {playLive()}
    }
    @discardableResult
    func stepPreview(_ direction:Int,repeating:Bool=false)->Bool {
        guard direction == -1 || direction == 1,canPlay,!scrubbing,let live,let info else {return false}
        let range=playbackRange ?? (songStart..<info.progress_seconds)
        let resume=playing
        if resume {
            // Updates time from the audio clock synchronously before stepping.
            playing=false
            live.pause(redraw:false)
        }
        time=min(range.upperBound,max(range.lowerBound,time+Double(direction)))
        if resume && practice.active != nil && time>=range.upperBound {time=range.lowerBound}
        if resume && time < range.upperBound-0.000001 {
            playLive(deferAudio:repeating)
        } else {
            live.seek(time)
            status="已定位 · "+transportTime(time)
        }
        return true
    }
    func restartLive(){
        let resume=playing
        pauseLive()
        time=playbackRange?.lowerBound ?? songStart
        if resume {playLive()}
        else {live?.seek(time);status="已定位 · "+transportTime(time)}
    }
    func seekChanged(_ seconds:Double){
        if playing {beginScrub()}
        time=seconds==0 ? songStart : seconds
        live?.seek(time,precise:!scrubbing)
    }
    private func beginScrub(){
        guard !scrubbing else {return}
        scrubbing=true
        resumeAfterSeek=playing
        if playing {
            playing=false
            live?.pause(redraw:false)
        }
    }
    func scrub(_ active:Bool){
        if active {beginScrub();return}
        surface.view?.focusPreview()
        scrubbing=false
        if let active=practice.active,!active.contains(time) {practice.enabled=false}
        let resume=resumeAfterSeek
        resumeAfterSeek=false
        if resume {playLive()}
        else {live?.seek(time);status="已定位 · "+transportTime(time)}
    }
    func rateChanged(){
        if playing {
            pauseLive()
            if exportSpeed != nil {playLive()}
        } else if exportSpeed != nil {
            refreshMotion()
        }
    }

    private func openStream() {
        do {
            let stream=try LivePreview(home:engine,temp:temp,arguments:args(auto:autoDifficulty),height:previewHeight,fps:previewFPS,
                                       surface:surface,noteRate:activeNoteRate,slideDelay:activeSlideDelay)
            live=stream
            stream.muted=muted
            stream.onTime={ [weak self] t in
                guard let self else {return}
                self.time=t
                guard !self.fullScreenPreview else {return}
                let fps=self.surface.measuredFPS
                if fps != self.measuredFPS {self.measuredFPS=fps}
            }
            stream.onFailure={ [weak self] reason in
                self?.resumeAfterLoad=false
                self?.releaseLive()
                self?.fail(reason)
            }
            stream.onEnd={ [weak self] in
                guard let self else {return}
                self.playing=false
                if self.repeatPlayback {
                    self.time=self.selectedRange?.lowerBound ?? self.songStart
                    self.playLive()
                } else {self.status="播放结束 · "+displayTime(self.time)}
            }
            var initial=true
            stream.onFrame={ [weak self] pic in
                guard let self else {return}
                self.surface.show(pic)
                if !self.hasFrame {self.hasFrame=true}
                guard initial else {return}
                initial=false
                self.busy=false
                let warning=self.info?.warnings.first ?? ""
                let sound=["mix":"原曲 + 击打","study":"练习伴奏 + 击打","track":"纯原曲","answer":"纯击打"]
                self.status=warning.isEmpty ? "就绪 · "+(sound[self.info?.mix ?? ""] ?? "本地素材") : "兼容提示 · "+warning
                if let notice=self.restoreNotice,warning.isEmpty {self.status=notice}
                self.restoreNotice=nil
                if let missing=self.info?.missing_sound_slots,!missing.isEmpty {
                    self.status="缺少击打音效 · "+missing.joined(separator:"、")
                }
                if self.resumeAfterLoad {
                    self.resumeAfterLoad=false
                    self.playLive()
                }
            }
            // Keep the inspected project open for the first frame and playback.
            // A retry still auto-selects difficulty until inspection succeeds.
            stream.inspect{[weak self,weak stream] data in
                guard let self,let stream,self.live===stream else {return}
                try self.loadPreview(data,stream:stream)
            }
        } catch {fail(error.localizedDescription)}
    }

    func chooseVideoDirectory() {
        pauseLive()
        let panel=NSOpenPanel()
        panel.title="设置整曲和片段的默认导出目录"
        panel.prompt="设为默认"
        panel.canChooseFiles=false
        panel.canChooseDirectories=true
        panel.canCreateDirectories=true
        panel.directoryURL=VideoDestination(library:library).directory
        guard panel.runModal() == .OK,let url=panel.url else {return}
        guard FileManager.default.isWritableFile(atPath:url.path) else {
            status="所选文件夹不可写，已保留原设置"
            return
        }
        VideoDestination.set(url)
        status="默认导出目录 · "+url.path
    }

    func openVideoDirectory() {
        let destination=VideoDestination(library:library)
        if let message=destination.message {status=message}
        if let directory=destination.directory {reveal(directory)}
    }

    func export(test:Bool) {
        guard !busy,let info,info.ready,let speed=exportSpeed,rangeWarning==nil else {return}
        pauseLive()
        let selection=selectedRange
        let rangeLabel=selection.map{ " · "+displayTime($0.lowerBound)+"–"+displayTime($0.upperBound) } ?? ""
        let suffix=speed==1 ? "" : " · \(speed)×"
        let url:URL
        if test {
            url=temp.appendingPathComponent(UUID().uuidString+".mp4")
        } else {
            let save=NSSavePanel()
            let destination=VideoDestination(library:library)
            if let url=destination.directory {save.directoryURL=url}
            if let message=destination.message {save.message=message}
            save.allowedContentTypes=[.mpeg4Movie]
            let label=layout=="focus" ? " - 谱面近景" : " - 节奏解析"
            let fileRange=rangeLabel.replacingOccurrences(of:":",with:"-")
            save.nameFieldStringValue=info.title.replacingOccurrences(of:"/",with:"-")+label+fileRange+suffix+".mp4"
            save.title=isExcerpt ? "导出片段" : "导出完整视频"
            guard save.runModal() == .OK,let selected=save.url else {return}
            if FileManager.default.fileExists(atPath:selected.path) {
                fail("请使用新文件名，保留已有导出。")
                return
            }
            url=selected
        }
        closeMovie()
        live?.trimIdle()
        encoding=true
        progress=0
        let title=isExcerpt ? "片段试听" : "8 秒试听"
        status=(test ? "正在生成"+title : (isExcerpt ? "正在导出片段" : "正在编码整曲"))+suffix
        var cmd=args()+["--export-speed",String(speed),"-o",url.path]
        if !externalPreview && hiddenElements != 0 {
            cmd+=["--hide",filters.map{$0.key}.joined(separator:",")]
        }
        if let selection {
            let start=selection.lowerBound
            let end=test ? min(selection.upperBound,start+8*speed) : selection.upperBound
            cmd+=["--start",String(start),"--end",String(end)]
        } else if test {
            let span=8*speed
            if time>0 {cmd+=["--start",String(max(0,min(time,info.progress_seconds-span)))]}
            cmd+=["--duration",String(span)]
        }
        execute(cmd) {_ in
            if !test {self.lastFile=url}
            self.showMovie(url,name:(test ? title : info.title+rangeLabel)+suffix)
            self.status=test ? "试听已生成，点播放检查音画" : "已导出并完成逐帧解码检查"
        }
    }

    func stop() {
        cancelled=true
        if process?.isRunning == true { process?.interrupt() }
    }
    func clean() {
        releaseLive()
        closeMovie()
        stop()
        try? FileManager.default.removeItem(at:temp)
    }
}

private struct AssetSelector:View {
    var symbol:String
    var label:String
    var extensions:[String]
    @Binding var selection:URL?
    var changed:()->Void
    var allowFolders=false
    var directory:URL?
    var defaultFile:URL?
    var body:some View {
        HStack(spacing:8){
            Button {
                if let file=openFile("选择"+label,extensions:extensions,folders:allowFolders || extensions.isEmpty,directory:directory) { selection=file;changed() }
            } label:{
                HStack(spacing:9) {
                    Image(systemName:symbol).foregroundColor(quiet).frame(width:16)
                    Text(label).font(.system(size:13))
                    Spacer()
                    Text(selection?.lastPathComponent ?? defaultFile.map{$0.lastPathComponent+" · 曲库默认"} ?? "自动").font(.system(size:12)).foregroundColor(accent)
                        .lineLimit(1).truncationMode(.middle).frame(maxWidth:118,alignment:.trailing)
                        .help((selection ?? defaultFile)?.path ?? "自动匹配")
                }.contentShape(Rectangle())
            }.buttonStyle(.plain)
            if selection != nil {
                Button { selection=nil;changed() } label:{Image(systemName:"xmark.circle.fill").foregroundColor(quiet)}
                    .buttonStyle(.plain).help(defaultFile == nil ? "恢复自动匹配" : "恢复默认资源")
            }
        }.frame(height:24)
    }
}

private struct FilmPlayer: NSViewRepresentable {
    let player: AVPlayer
    func makeNSView(context:Context) -> AVPlayerView {
        let view=AVPlayerView()
        view.controlsStyle = .floating
        view.showsFullScreenToggleButton = true
        view.videoGravity = .resizeAspect
        view.player=player
        return view
    }
    func updateNSView(_ view:AVPlayerView,context:Context) {
        if view.player !== player { view.player=player }
    }
    static func dismantleNSView(_ view:AVPlayerView,coordinator:Void) {
        view.player?.pause()
        view.player=nil
    }
}

private struct FlowControl:View {
    let title:String
    @Binding var override:Double?
    let current:Double
    let range:ClosedRange<Double>
    let step:Double
    let format:String
    var zeroLabel:String?=nil
    var changed:()->Void
    private var value:Double { override ?? current }
    private func display(_ number:Double)->String {
        if let zeroLabel,abs(number)<0.00001 {return zeroLabel}
        return String(format:format,number)
    }
    private func set(_ next:Double) {
        override = max(range.lowerBound,min(range.upperBound,(next * 1000).rounded()/1000))
        changed()
    }
    var body:some View {
        HStack(spacing:7) {
            Text(title).font(.system(size:12)).foregroundColor(quiet).frame(width:60,alignment:.leading)
            Button(action:{set(value-step)}){Image(systemName:"minus").frame(width:14)}
                .accessibilityLabel("调低"+title).disabled(value<=range.lowerBound+0.00001)
            Menu {
                ForEach(0...Int(((range.upperBound-range.lowerBound)/step).rounded()),id:\.self) {n in
                    let val=range.lowerBound+Double(n)*step
                    Button(display(val)){set(val)}
                }
            } label:{
                Text(display(value)).monospacedDigit().foregroundColor(accent)
            }.frame(minWidth:86).accessibilityLabel(title)
            Button(action:{set(value+step)}){Image(systemName:"plus").frame(width:14)}
                .accessibilityLabel("调高"+title).disabled(value>=range.upperBound-0.00001)
        }.controlSize(.regular)
    }
}

// These point to the same unmodified WAV files that the renderer reads.
// Auditioning a sample never replaces the user's selected sound bank.
private struct SoundLibrary: View {
    private struct Sample: Identifiable {
        let title:String
        let id:String
        var url:URL
        static func fallback(_ id:String) -> URL {
            home.appendingPathComponent("studio/assets/SFX/"+id+".wav")
        }
        init(_ title:String,_ name:String){self.title=title;self.id=name;self.url=Self.fallback(name)}
    }
    private static let sounds=[
        Sample("TAP","tap_perfect"), Sample("EX","tap_ex"),
        Sample("TOUCH","touch"), Sample("SLIDE","slide"),
        Sample("绝赞击打","break_tap"), Sample("绝赞奖励","break"),
        Sample("绝赞滑条启动","slide_break_start"), Sample("绝赞滑条完成","slide_break_slide"),
        Sample("触摸长按","touch_Hold_riser"), Sample("烟花","touch_hanabi"),
        Sample("应答拍手","answer"), Sample("开头预备拍","answer_clock")
    ]
    private let rows:[Sample]
    private let bankLabel:String
    private let hint:String
    private let isArchive:Bool
    init(bank:URL?) {
        var files=Self.sounds
        var count=0
        if let bank,bank.hasDirectoryPath {
            let folder=["SFX","StreamingAssets/SFX","Assets/StreamingAssets/SFX"]
                .map{bank.appendingPathComponent($0)}.first{FileManager.default.fileExists(atPath:$0.path)} ?? bank
            for i in files.indices {
                let id=files[i].id
                let ids=id=="answer_clock" ? [id,"clock"] : [id]
                let match=ids.flatMap{key in
                    ["wav","flac","ogg","mp3","m4a"].map{folder.appendingPathComponent(key+"."+$0)}
                }
                    .first{FileManager.default.isReadableFile(atPath:$0.path)}
                if let match {files[i].url=match;count+=1}
            }
        }
        rows=files.filter{FileManager.default.isReadableFile(atPath:$0.url.path)}
        isArchive=bank?.pathExtension.lowercased()=="zip"
        bankLabel=isArchive ? "音效压缩包" : (count>0 ? "\(bank?.lastPathComponent ?? "sfx") · \(count) 项本地音效" :
            (rows.isEmpty ? "尚未找到音效" : "本机备用音效"))
        hint=isArchive ? "请通过片段试听核对 ZIP 中的音效。" :
            (rows.isEmpty ? "将音效文件放入 sounds/sfx，或在左侧「击打音效」中选择音效目录。" :
                (rows.count>count && count>0 ? "单击播放，再点停止。部分音效来自本机备用目录。" : "单击播放，再点停止。"))
    }
    @State private var player:AVAudioPlayer?
    @State private var selection:String?
    @State private var gain=0.35
    @State private var error=""
    @Environment(\.dismiss) var dismiss

    private func stop(){
        player?.stop()
        player=nil
        selection=nil
    }
    private func toggle(_ item:Sample){
        let same=selection == item.id && player?.isPlaying == true
        stop()
        error=""
        if same {return}
        do {
            let playback=try AVAudioPlayer(contentsOf:item.url)
            playback.volume=Float(gain)
            guard playback.play() else {error="未能启动音频输出";return}
            player=playback
            selection=item.id
        } catch let failure {
            error=failure.localizedDescription
        }
    }
    private func sampleButton(_ item:Sample) -> some View {
        let active=selection==item.id
        return Button {toggle(item)} label:{
            HStack(spacing:11) {
                Image(systemName:active ? "stop.fill" : "play.fill")
                    .foregroundColor(accent).frame(width:17)
                VStack(alignment:.leading,spacing:3){
                    Text(item.title).font(.system(size:13,weight:.medium))
                    Text(item.url.lastPathComponent)
                        .font(.system(size:11,design:.monospaced)).foregroundColor(quiet)
                        .lineLimit(1).minimumScaleFactor(0.9)
                }
                Spacer(minLength:0)
            }.padding(.horizontal,7).frame(width:211,height:43,alignment:.leading)
        }.buttonStyle(.bordered).tint(active ? accent.opacity(0.22) : nil)
        .accessibilityLabel((active ? "停止" : "试听")+item.title)
        .help(item.url.path)
    }
    var body:some View {
        VStack(alignment:.leading,spacing:14) {
            HStack {
                Text(bankLabel).font(.system(size:17,weight:.semibold))
                Spacer()
                Button("完成"){ stop();dismiss() }.keyboardShortcut(.cancelAction)
            }
            Text(hint)
                .font(.system(size:12)).foregroundColor(quiet)
            if !rows.isEmpty && !isArchive {
                LazyVGrid(columns:[GridItem(.flexible()),GridItem(.flexible())],spacing:8) {
                    ForEach(rows){ item in sampleButton(item) }
                }
                HStack {
                    Text("试听音量")
                    Slider(value:$gain,in:0...1,step:0.05)
                        .accessibilityLabel("试听音量")
                        .onChange(of:gain){player?.volume=Float($0)}
                    Text("\(Int((gain*100).rounded()))%").monospacedDigit().frame(width:40)
                    Button("停止"){stop()}.disabled(selection==nil)
                }
            }
            if !error.isEmpty {Text(error).foregroundColor(.orange).font(.caption)}
        }.padding(18).frame(width:540)
        .onReceive(Timer.publish(every:0.07,on:.main,in:.common).autoconnect()){ _ in
            if let player, !player.isPlaying {stop()}
        }.onDisappear{stop()}
    }
}

private struct PreviewTransport:View {
    @ObservedObject var m:StudioModel
    @ObservedObject private var playhead:PreviewPlayhead
    init(m:StudioModel) {
        self.m=m
        playhead=m.playhead
    }
    private var fullScreenButton:some View {
        Button(action:m.toggleFullScreenPreview){
            Image(systemName:m.fullScreenPreview ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
                .font(.system(size:14,weight:.medium))
                .frame(width:22,height:22).contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel(m.fullScreenPreview ? "退出全屏" : "全屏预览")
            .help(m.fullScreenPreview ? "退出全屏 (Esc)" : "全屏预览")
            .disabled(!m.fullScreenPreview && (!m.hasFrame || m.busy || m.problem))
    }
    var body:some View {
        HStack(spacing:9){
            Button(action:m.restartLive){
                Image(systemName:"backward.end.fill").frame(width:16)
            }.buttonStyle(.plain).disabled(!m.canPlay)
                .accessibilityLabel("回到起点").help("回到当前片段或整曲的起点")
            Button(action:m.togglePlay) {
                Label(m.playing ? "暂停" : "播放",systemImage:m.playing ? "pause.fill":"play.fill")
                    .frame(minWidth:56)
            }.buttonStyle(.borderedProminent).controlSize(.regular).keyboardShortcut(.space,modifiers:[])
                .disabled(!m.canPlay && !m.playing).help("空格键播放或暂停，无需导出")
            Text(transportTime(playhead.displayed)).monospacedDigit().foregroundColor(accent)
            Slider(value:Binding(get:{max(0,playhead.displayed)},set:m.seekChanged),in:0...max(0.01,m.info?.progress_seconds ?? 170),onEditingChanged:m.scrub)
                .accessibilityLabel("谱面进度").disabled(m.busy || m.info?.ready != true)
                .help("← 回退 1 秒，→ 快进 1 秒")
                .overlay { LoopMarkers(loop:m.practice,duration:m.info?.progress_seconds ?? 0) }
            Text(displayTime(m.info?.progress_seconds ?? 0)).monospacedDigit().foregroundColor(quiet)
            PracticeControls(m:m)
            Button {m.muted.toggle()} label:{
                Image(systemName:m.muted ? "speaker.slash.fill":"speaker.wave.2.fill")
                    .foregroundColor(m.muted ? accent : quiet).frame(width:21)
            }.buttonStyle(.plain).accessibilityLabel(m.muted ? "取消预览静音" : "预览静音")
                .help("仅影响实时播放，导出和系统音量不变")
            if m.fullScreenPreview {
                fullScreenButton.keyboardShortcut(.cancelAction)
            } else {
                fullScreenButton
            }
        }.font(.system(size:12,design:.monospaced))
    }
}

private struct FullScreenPreview:View {
    @ObservedObject var m:StudioModel
    @State private var controlsVisible=true
    @State private var overControls=false
    @State private var lastMotion=Date()

    private func showControls(force:Bool=false){
        guard force || !controlsVisible || Date().timeIntervalSince(lastMotion)>0.2 else {return}
        lastMotion=Date()
        controlsVisible=true
    }
    var body:some View {
        ZStack {
            Color.black.ignoresSafeArea()
            PreviewPanel(surface:m.surface,onPracticeKey:m.practiceKey) { direction,repeating in
                m.stepPreview(direction,repeating:repeating)
            }.aspectRatio(16/9,contentMode:.fit)
        }
        .overlay(alignment:.bottom) {
            VStack(spacing:6) {
                if m.practice.hasPoint {LoopReadout(loop:m.practice)}
                PreviewTransport(m:m)
            }
                .padding(.horizontal,18).padding(.vertical,12)
                .background(.black.opacity(0.86),in:RoundedRectangle(cornerRadius:12))
                .onHover { over in overControls=over;showControls(force:true) }
                .padding(20)
                .opacity(controlsVisible ? 1:0).allowsHitTesting(controlsVisible)
        }
        .onContinuousHover { phase in
            if case .active=phase {showControls()}
        }
        .task(id:lastMotion) {
            guard !overControls else {return}
            try? await Task.sleep(nanoseconds:2_000_000_000)
            if !Task.isCancelled && !overControls {
                withAnimation(.easeOut(duration:0.18)){controlsVisible=false}
            }
        }
        .onChange(of:controlsVisible) {m.playhead.visible=$0}
        .onChange(of:m.practice){_ in showControls(force:true)}
        .onAppear {m.surface.view?.focusPreview()}
        .onDisappear {m.playhead.visible=true}
    }
}

struct Studio: View {
    @ObservedObject var m:StudioModel
    @State private var audition=false
    @State private var showDetails=false
    let names = ["Easy","Basic","Advanced","Expert","Master","Re:Master","Utage"]
    func label(_ s:String) -> some View {
        Text(s).font(.system(size:12,weight:.medium)).foregroundColor(quiet)
    }
    private var closeChartButton:some View {
        Button("关闭谱面",action:m.closeChart)
            .disabled(m.encoding)
            .help(m.encoding ? "请先等待导出结束或取消生成" : "停止播放并返回选曲，不删除文件")
    }
    @ViewBuilder private var sourceControls: some View {
            HStack(spacing:9){
                Image(systemName:"waveform").font(.system(size:23,weight:.semibold)).foregroundColor(accent)
                Text("谱面节奏制片").font(.system(size:21,weight:.semibold))
                Spacer()
            }.padding(.bottom,5)
            Button(action:m.chooseChart){
                Label("导入 ADX、ZIP、TXT 或目录",systemImage:"folder.badge.plus").frame(maxWidth:.infinity)
            }.controlSize(.large).disabled(m.busy)
            HStack(spacing:7) {
                Text(m.source.map { $0.deletingLastPathComponent().lastPathComponent+" / "+$0.lastPathComponent } ?? "尚未选择谱面")
                    .foregroundColor(quiet).font(.caption).lineLimit(1).truncationMode(.middle)
                    .help(m.source?.path ?? "选择单曲文件夹、ADX、ZIP 或 maidata.txt")
                Spacer(minLength:0)
                if m.source != nil {closeChartButton.controlSize(.small).fixedSize()}
            }
            Picker("难度",selection:Binding(get:{m.difficulty},set:m.selectDifficulty)){
                ForEach(1...7,id:\.self){ i in Text(names[i-1]).tag(i) }
            }.disabled(m.source == nil || m.busy)
            Divider()
    }

    @ViewBuilder private var artControls: some View {
            Picker("画面",selection:$m.layout){
                Text("节奏解析").tag("rhythm")
                Text("谱面近景").tag("focus")
            }.pickerStyle(.segmented).onChange(of:m.layout){_ in m.analyze()}
            label("外部资源")
            AssetSelector(symbol:"music.note",label:"音乐",extensions:["mp3","wav","m4a","flac","ogg"],selection:$m.audio,changed:m.analyze)
            AssetSelector(symbol:"photo",label:"曲绘",extensions:["jpg","jpeg","png","webp"],selection:$m.art,changed:m.analyze)
            AssetSelector(symbol:"paintpalette",label:"谱面皮肤",extensions:["zip"],selection:$m.skin,changed:m.analyze,allowFolders:true,directory:m.library.skins,defaultFile:m.library.skin)
                .help(m.currentSkin?.path ?? "选择一套皮肤或 ZIP。曲库默认路径为 Skins/skin。")
            if let info=m.info,info.renderer != "external" {
                let caption=info.skin.isEmpty ? "还未选择皮肤" : "已载入 · "+info.skin+" · "+String(info.skin_overrides.count)+" 张"
                HStack(spacing:6) {
                    Text(caption)
                        .font(.caption).foregroundColor(quiet).lineLimit(1).truncationMode(.middle)
                        .help(info.renderer)
                    Spacer(minLength:0)
                    Toggle("粉色星星头",isOn:$m.pinkStarHeads)
                        .toggleStyle(.checkbox).controlSize(.small).fixedSize()
                        .disabled(info.skin.isEmpty || m.externalPreview)
                        .help("蓝色星星头改成和普通 TAP 一样的粉色。黄星、绝赞和滑动的星星保持原色。预览和导出都生效。")
                }
            }
    }

    private var countInControls:some View {
        let labels=["clock_count":"跟谱","meter":"拍号","default":"默认","manual":"标注"]
        let follow=m.info.map{(labels[$0.clock_source] ?? "跟谱")+" · \($0.clock_count) 拍"} ?? "跟谱"
        let source=["clock_count":"谱面指定","meter":"首小节拍数","default":"谱面未写拍数，默认","manual":"手动指定"]
        let hint=m.info.map{
            (source[$0.clock_source] ?? "跟谱")+" \($0.clock_count) 拍，开头 \(String(format:"%g",$0.clock_bpm)) BPM。"
        } ?? ""
        return HStack(spacing:7) {
            label("预备拍")
            Picker("预备拍位置",selection:Binding(get:{m.countIn},set:{
                m.setCountIn($0,beats:m.clockCount)
            })) {
                Text("自动").tag("auto")
                Text("曲前").tag("before")
                Text("关闭").tag("off")
            }.labelsHidden().frame(width:70)
            Picker("预备拍数",selection:Binding(get:{m.clockCount ?? 0},set:{
                m.setCountIn(m.countIn,beats:$0==0 ? nil : $0)
            })) {
                Text(m.clockCount==nil ? follow : "跟谱").tag(0)
                Divider()
                ForEach(1...16,id:\.self){n in Text("\(n) 拍").tag(n)}
            }.labelsHidden().disabled(m.countIn=="off")
        }.disabled(m.mode=="track" || m.hitVolume==0 || m.answerVolume==0)
            .help(hint+"自动会在前奏空拍里打拍，来不及就提前到曲前。片段和起止循环不打预备拍。")
    }

    @ViewBuilder private var soundControls: some View {
            AssetSelector(symbol:"speaker.wave.2",label:"击打音效",extensions:["zip"],selection:$m.sounds,changed:m.analyze,allowFolders:true,directory:m.library.banks,defaultFile:m.library.sounds)
                .help(m.currentSounds?.path ?? "选择音效目录或 ZIP。曲库默认路径为 sounds/sfx。")
            Picker("声音",selection:$m.mode){
                Text("自动").tag("auto");Text("歌曲 + 击打").tag("mix");Text("纯歌曲").tag("track")
                Text("纯击打").tag("answer");Text("合成练习伴奏").tag("study")
            }.onChange(of:m.mode){_ in m.analyze()}
            HStack(spacing:7) {
                label("音效总量")
                Slider(value:$m.hitVolume,in:0...2,step:0.05,onEditingChanged:m.volumeChanged)
                Text("\(Int((m.hitVolume*100).rounded()))%").font(.caption.monospacedDigit()).frame(width:38)
            }.disabled(m.mode=="track")
            HStack(spacing:7) {
                label("应答拍手")
                Slider(value:$m.answerVolume,in:0...2,step:0.05,onEditingChanged:m.volumeChanged)
                Text("\(Int((m.answerVolume*100).rounded()))%").font(.caption.monospacedDigit()).frame(width:38)
            }.disabled(m.mode=="track" || m.hitVolume==0)
                .help("调节应答拍手和开头预备拍。调到 0% 可只听各类音符音效。")
            countInControls
            if let info=m.info,m.countIn != "off",info.clock_count>0,info.mix != "track",
               m.hitVolume>0,m.answerVolume>0,info.samples["answer_clock"]==nil,info.samples["clock"]==nil {
                Text("预备拍缺少 answer_clock.wav").font(.caption).foregroundColor(quiet)
            }
            Divider()
    }

    @ViewBuilder private var speedControls: some View {
            HStack {
                label("流速")
                Spacer()
                Button("恢复默认"){m.resetSpeed();m.analyze()}
                    .font(.system(size:11)).buttonStyle(.plain).foregroundColor(accent)
            }
            FlowControl(title:"拍击流速",override:$m.tapSpeed,current:m.info?.tap_speed ?? 7,
                        range:1...10,step:0.25,format:"%.2f",changed:m.requestFrame)
                .help("TAP、HOLD 和星星头共用 MajdataPlay 流速刻度，每档 0.25")
            FlowControl(title:"触摸流速",override:$m.touchSpeed,current:m.info?.touch_speed ?? 7,
                        range:1...10,step:0.25,format:"%.2f",changed:m.requestFrame)
                .help("独立调整 TOUCH 和 TOUCH HOLD 的出现时间")
            FlowControl(title:"星星流速",override:$m.slideDelay,current:m.info?.slide_delay ?? 0,
                        range:-1...1,step:0.1,format:"%+.1f",zeroLabel:"+0",changed:m.refreshMotion)
                .disabled(m.externalPreview)
                .help(m.externalPreview ? "外部视频里的星星无法调整" : "负数提前亮轨，正数推迟亮轨。起滑和收尾时间不变。")
            FlowControl(title:"底栏滚速",override:$m.laneSpeed,current:m.info?.lane_speed ?? 1,
                        range:0.50...2,step:0.05,format:"%.2f×",changed:m.requestFrame)
                .help("只影响横向节奏条。1.00× 在 1080p 下为每秒 960 像素")
    }

    @ViewBuilder private var fineControls: some View {
            DisclosureGroup("偏移与手工标注",isExpanded:$showDetails) {
            VStack(alignment:.leading,spacing:8) {
            AssetSelector(symbol:"film",label:"确认视频",extensions:["mov","mp4","mkv"],selection:$m.clip,changed:m.analyze)
            AssetSelector(symbol:"pencil.line",label:"手工标注",extensions:["json"],selection:$m.marks,changed:m.analyze)
            FlowControl(title:"滑条偏移",override:$m.slideOffset,current:m.info?.slide_offset ?? 0,
                        range:-0.5...0.5,step:0.025,format:"%+.3f s",changed:m.requestFrame)
                .disabled(m.externalPreview)
                .help("在星星流速的基础上按秒微调亮轨时机，正数推迟")
            HStack{
                VStack(alignment:.leading,spacing:6){
                    label("谱面偏移 (秒)")
                    TextField("0",text:$m.adjustment).onSubmit(m.analyze)
                }
                VStack(alignment:.leading,spacing:6){
                    label("视频跳过 (秒)")
                    TextField("0",text:$m.skip).onSubmit(m.analyze)
                }
            }
            Toggle("兼容不规范谱面",isOn:Binding(get:{!m.strict},set:{m.strict = !$0;m.analyze()}))
                .font(.system(size:12)).foregroundColor(quiet)
            }.padding(.top,4)
            }.font(.system(size:12)).foregroundColor(quiet)
            Divider()
    }

    @ViewBuilder private var outputControls: some View {
            HStack {
                label("谱面 Note")
                Slider(value:$m.noteScale,in:0.6...1.5,step:0.05,onEditingChanged:{active in
                    if !active {m.requestFrame()}
                })
                Text("\(Int((m.noteScale*100).rounded()))%").font(.caption.monospacedDigit()).frame(width:36)
            }
            HStack {
                label("节奏圆点")
                Slider(value:$m.laneScale,in:0.6...1.4,step:0.05,onEditingChanged:{active in
                    if !active {m.requestFrame()}
                })
                Text("\(Int((m.laneScale*100).rounded()))%").font(.caption.monospacedDigit()).frame(width:36)
            }
            Divider()
            label("导出设置")
            Picker("分辨率",selection:$m.height){ Text("1080p").tag(1080);Text("720p").tag(720) }
                .pickerStyle(.segmented)
            Picker("帧率",selection:$m.rate){ ForEach([30,60,120],id:\.self){Text("\($0) fps").tag($0)} }
                .pickerStyle(.segmented)
            Button("重新载入配置",action:m.analyze).frame(maxWidth:.infinity).disabled(m.source == nil)
    }
    var settings:some View {
        ScrollView {
        VStack(alignment:.leading,spacing:9){
            sourceControls
            Group {
                artControls
                soundControls
                speedControls
                fineControls
                outputControls
            }.disabled(m.busy)
            Spacer(minLength:0)
        }.padding(.horizontal,19).padding(.vertical,16).frame(width:287)
        }.frame(width:287).background(surface)
    }
    private var libraryMenu: some View {
        Menu("资源目录") {
            Button("打开资源根目录"){m.openLibraryFolder(m.library.root)}
            Button("歌曲与谱面 · Songs"){m.openLibraryFolder(m.library.songs)}
            Button("谱面皮肤 · Skins/skin"){m.openLibraryFolder(m.library.skinFolder)}
            Button("击打音效 · sounds/sfx"){m.openLibraryFolder(m.library.soundFolder)}
            Button("打开导出目录"){m.openVideoDirectory()}
            Button("设置默认导出目录…"){m.chooseVideoDirectory()}
            Button("恢复曲库导出目录 · Exports"){
                VideoDestination.set(nil)
                m.status="默认导出目录 · "+m.library.exports.path
            }
            if ResourceLibrary.isDirectory(m.library.root.appendingPathComponent("references")) {
                Button("参考资料 · references"){m.reveal(m.library.root.appendingPathComponent("references"))}
            }
            if ResourceLibrary.isDirectory(m.library.root.appendingPathComponent("Archives")) {
                Button("原始备份 · Archives"){m.reveal(m.library.root.appendingPathComponent("Archives"))}
            }
            if FileManager.default.isReadableFile(atPath:m.library.root.appendingPathComponent("资源放置说明.txt").path) {
                Button("本地资源放置说明"){m.reveal(m.library.root.appendingPathComponent("资源放置说明.txt"))}
            }
        }
    }
    var catalogMenu: some View {
        Menu {
            if m.source != nil {closeChartButton}
            Button("设置资源目录…"){m.chooseLibrary()}
            Button("下载与放置说明"){m.openGuide()}
            Button("打开曲库 · Songs"){m.openLibraryFolder(m.library.songs)}
            Button("刷新曲库"){m.refreshLibrary(reload:true)}
            libraryMenu
            Divider()
            if !m.libraryError.isEmpty {
                Text("读取曲库失败 · "+m.libraryError)
            } else if m.catalog.songs.isEmpty {
                Text("请将单曲目录、ADX 或 ZIP 放入 Songs")
            } else {
                Text("本地曲库 · \(m.catalog.songs.count) 首")
                ForEach(m.catalog.songs) { song in
                    Button("编辑 · "+song.title){m.editSong(song)}
                }
            }
            if !m.catalog.skipped.isEmpty {
                Menu("未识别 · \(m.catalog.skipped.count) 项") {
                    ForEach(m.catalog.skipped,id:\.self) { path in
                        Button(path){NSWorkspace.shared.activateFileViewerSelecting([m.library.root.appendingPathComponent(path)])}
                    }
                }
            }
        } label:{ Label("曲库与资源",systemImage:"music.note.list") }.fixedSize()
    }
    private var rangeControl:some View {
        VStack(spacing:8) {
            HStack(spacing:10) {
                Picker("导出范围",selection:Binding(get:{m.isExcerpt},set:m.setExcerpt)) {
                    Text("整曲").tag(false)
                    Text("片段").tag(true)
                }.labelsHidden().pickerStyle(.segmented).frame(width:116)
                if m.isExcerpt {
                    TextField("00:00.000",text:$m.rangeStart).frame(width:90)
                        .monospacedDigit().accessibilityLabel("片段起点")
                    Button("设为起点"){m.rangeStart=displayTime(m.time)}
                        .help("将进度条当前位置作为片段的起点")
                    Text("至").foregroundColor(quiet)
                    TextField("00:00.000",text:$m.rangeEnd).frame(width:90)
                        .monospacedDigit().accessibilityLabel("片段终点")
                    Button("设为终点"){m.rangeEnd=displayTime(m.time)}
                        .help("将进度条当前位置作为片段的终点")
                    Button("重置"){m.resetRange()}.buttonStyle(.plain).foregroundColor(accent)
                } else {
                    if m.practice.hasPoint {
                        LoopReadout(loop:m.practice)
                        if m.practice.range != nil {
                            Button("用作导出片段",action:m.copyLoopToExcerpt).buttonStyle(.plain).foregroundColor(accent)
                        }
                    } else {
                        Text("保留原曲前奏和尾音").font(.caption).foregroundColor(quiet)
                    }
                }
                Spacer(minLength:0)
            }
            if m.isExcerpt {
                GeometryReader { geo in
                    if let r=m.selectedRange,let length=m.info?.progress_seconds,length>0 {
                        let unit=geo.size.width/CGFloat(length)
                        Capsule().fill(accent).frame(width:max(1,CGFloat(r.upperBound-r.lowerBound)*unit))
                            .offset(x:CGFloat(r.lowerBound)*unit)
                    }
                }.frame(height:3).background(quiet.opacity(0.23)).clipShape(Capsule())
            }
        }.controlSize(.regular).disabled(m.busy || m.info==nil)
        .help("按原谱进度指定时间。支持 01:20.500 或 80.5 秒，也可拖动进度条后点设为起点或终点。")
    }
    private var exportSpeedControl:some View {
        HStack(spacing:6) {
            VStack(alignment:.leading,spacing:2){
                Text("播放 / 导出倍速").font(.system(size:13,weight:.medium))
                if m.exportSpeed == nil {
                    Text("限 0.25–4.00").font(.caption).foregroundColor(.orange)
                } else if let duration=m.estimatedDuration {
                    Text("预计 "+duration).font(.system(size:11).monospacedDigit()).foregroundColor(quiet)
                }
            }.frame(width:107,alignment:.leading)
            TextField("1.00",text:$m.exportSpeedText)
                .accessibilityLabel("导出倍速").frame(width:65)
                .multilineTextAlignment(.trailing).monospacedDigit()
                .foregroundColor(m.exportSpeed == nil ? .orange : accent)
            Text("×").foregroundColor(quiet)
            Menu {
                ForEach(["0.25","0.50","0.60","0.70","0.75","0.80","0.85","0.90","0.95","1.00","1.10","1.25","1.50","2.00","3.00","4.00"],id:\.self) { value in
                    Button(value+"×"){m.exportSpeedText=value}
                }
            } label: { Text("选档") }.fixedSize().accessibilityLabel("常用导出倍速")
        }.fixedSize().controlSize(.regular).disabled(m.busy)
        .help("可输入 0.25 到 4.00 之间的小数。实时播放、试听和导出时同步改变画面、音乐和击打速度，保留音高。输入 1 恢复原速。")
    }
    private var emptyProject:some View {
        let setup = !m.library.hasSongsFolder && m.catalog.songs.isEmpty
        return VStack(spacing:14) {
            Image(systemName:setup ? "folder.badge.plus" : "waveform")
                .font(.system(size:38,weight:.medium)).foregroundColor(accent)
            Text(setup ? "设置本地曲库" : "打开谱面").font(.title2.bold())
            if setup {
                Text("新建或选择外部资源目录，也可以直接导入单曲。")
                    .foregroundColor(quiet)
                HStack(spacing:22) {
                    ForEach([("谱面","Songs"),("皮肤","Skins/skin"),("音效","sounds/sfx"),("视频","Exports")],id:\.0) { name,path in
                        VStack(spacing:5) {
                            label(name)
                            Text(path).font(.system(size:13,design:.monospaced))
                        }
                    }
                }.padding(14).background(surface).cornerRadius(9)
            } else {
                Text("选择本地歌曲，或导入单曲文件夹、ADX、ZIP 或 maidata.txt")
                    .font(.callout).foregroundColor(quiet)
                Text("曲库默认皮肤放入 Skins/skin，击打音效放入 sounds/sfx。")
                    .font(.callout).foregroundColor(quiet)
            }
            HStack(spacing:12) {
                if setup {
                    Button("设置资源目录…",action:m.chooseLibrary).buttonStyle(.borderedProminent)
                    Button("导入谱面",action:m.chooseChart)
                } else {
                    Button(action:m.chooseChart) {
                        Label("导入谱面",systemImage:"folder.badge.plus")
                    }.buttonStyle(.borderedProminent)
                    if !m.catalog.songs.isEmpty {
                        Menu("从曲库选择") {
                            ForEach(m.catalog.songs) { song in
                                Button(song.title) { m.editSong(song) }
                            }
                        }.fixedSize()
                    } else {
                        Button("打开曲库"){m.openLibraryFolder(m.library.songs)}
                    }
                }
            }.controlSize(.large).padding(.top,5)
            Button("下载与放置说明",action:m.openGuide).buttonStyle(.link)
        }.disabled(m.busy)
    }

    private var missingSkin:some View {
        VStack(spacing:13) {
            Image(systemName:"paintpalette").font(.system(size:38)).foregroundColor(accent)
            Text("选择谱面皮肤").font(.title2.bold())
            Text("将 TapSkins 等文件夹放入 Skins/skin，或选择一套 MajdataPlay 皮肤。")
                .font(.callout).foregroundColor(quiet)
            HStack {
                Button("选择皮肤文件夹或 ZIP") {
                    if let file=openFile("选择 MajdataPlay 皮肤",extensions:["zip"],folders:true,directory:m.library.skins) {
                        m.skin=file;m.analyze()
                    }
                }.buttonStyle(.borderedProminent)
                Button("设置资源目录…",action:m.chooseLibrary)
                Button("重新载入",action:m.analyze)
            }.controlSize(.large)
            Button("下载与放置说明",action:m.openGuide).buttonStyle(.link)
        }.disabled(m.busy)
    }

    private var missingSounds:some View {
        HStack(spacing:10) {
            Image(systemName:"speaker.badge.exclamationmark").foregroundColor(.orange)
            Text("请将音效放入 sounds/sfx").font(.callout)
            Spacer(minLength:0)
            Button("选择音效") {
                if let bank=openFile("选择击打音效",extensions:["zip"],folders:true,directory:m.library.banks) {
                    m.sounds=bank;m.analyze()
                }
            }.buttonStyle(.borderedProminent)
            Button("关闭击打音效"){m.hitVolume=0;m.analyze()}
                .help("将音效总量调至 0%，保留歌曲或练习伴奏。")
            Button("下载与放置说明",action:m.openGuide).buttonStyle(.link)
        }.disabled(m.busy)
    }

    var preview: some View {
        VStack(alignment:.leading,spacing:17){
            HStack{
                VStack(alignment:.leading,spacing:4) {
                    Text(m.player == nil ? (m.info?.title ?? "谱面预览") : m.movieLabel)
                        .font(.system(size:22,weight:.bold)).lineLimit(1)
                    Text(m.player == nil ? (m.info?.metadata["artist"] ?? "本地制片") : "成片预览 · 点击下方按钮返回工程")
                        .font(.system(size:13)).foregroundColor(quiet)
                }
                Spacer()
                if m.player==nil {
                    Menu {
                        Picker("预览分辨率",selection:$m.previewHeight){
                            Text("1080p").tag(1080)
                            Text("720p").tag(720)
                        }
                        Picker("预览目标帧率",selection:$m.previewFPS){
                            ForEach([30,60,120],id:\.self){ fps in Text("\(fps) fps").tag(fps) }
                        }
                    } label:{Text(m.monitorTitle).monospacedDigit()}
                        .fixedSize().disabled(m.busy)
                        .help("播放时显示上一秒实际呈现的帧率。预览画质和目标帧率不改变导出设置。")
                        .onChange(of:m.previewHeight){_ in m.qualityChanged()}
                        .onChange(of:m.previewFPS){_ in m.qualityChanged()}
                }
                if m.player != nil { Button("返回工程"){ m.closeMovie(); m.status="就绪" } }
                Button {m.pauseLive();m.player?.pause();audition=true} label:{
                    Label("试听音效",systemImage:"speaker.wave.2")
                }.fixedSize().help("试听当前目录里的单项音效。压缩包请用片段试听。")
                    .popover(isPresented:$audition,arrowEdge:.bottom){SoundLibrary(bank:m.currentSounds)}
                catalogMenu.disabled(m.busy)
            }
            ZStack{
                Rectangle().fill(.black)
                if let player=m.player {
                    FilmPlayer(player:player)
                } else if m.source == nil {
                    emptyProject
                } else if m.hasFrame,!m.problem {
                    PreviewPanel(surface:m.surface,onPracticeKey:{ !audition && m.practiceKey($0) }) { direction,repeating in
                        !audition && m.stepPreview(direction,repeating:repeating)
                    }
                    .help("← 回退 1 秒，→ 快进 1 秒，空格播放或暂停")
                } else if m.info?.needsSkin==true {
                    missingSkin
                } else if m.problem {
                    VStack(spacing:14) {
                        Image(systemName:"exclamationmark.triangle").font(.largeTitle).foregroundColor(.orange)
                        Text(m.status).multilineTextAlignment(.center).lineLimit(5).textSelection(.enabled)
                        HStack {
                            Button("重新载入",action:m.analyze)
                            Button("下载与放置说明",action:m.openGuide)
                        }
                    }.padding(24)
                } else {
                    Image(systemName:"music.note.list").font(.largeTitle).foregroundColor(quiet)
                }
            }.aspectRatio(16/9,contentMode:.fit).clipShape(RoundedRectangle(cornerRadius:8))
            if let info=m.info,m.player==nil,!info.needsSkin,info.needsSounds {
                missingSounds
            } else if m.source != nil && m.player==nil {
                PreviewTransport(m:m)
            }
            if let info=m.info,m.player==nil {
                ChartStatistics(m:m,info:info)
            }
            Spacer(minLength:0)
            if m.encoding { ProgressView(value:m.progress).progressViewStyle(.linear) }
            if m.source != nil && m.player==nil && !m.encoding { rangeControl }
            HStack(spacing:12){
                if m.busy { ProgressView().controlSize(.small) }
                Text(m.rangeWarning ?? m.status).font(.system(size:12)).lineLimit(3)
                    .foregroundColor(m.problem || m.rangeWarning != nil ? .orange:quiet)
                    .help(m.rangeWarning ?? m.status).textSelection(.enabled)
                Spacer()
                if m.encoding {
                    Text("\(Int(m.progress*100))%").monospacedDigit()
                    Button("取消生成",action:m.stop)
                } else if m.player != nil {
                    if m.hasAlternate {
                        Picker("播放音轨",selection:Binding(get:{m.selectedAudio},set:{m.switchAudio($0)})) {
                            Text("原曲 + 击打").tag(0)
                            Text("纯原曲").tag(1)
                        }.labelsHidden().pickerStyle(.segmented).frame(width:218)
                    }
                    if let file=m.lastFile { Button("在 Finder 中查看"){ NSWorkspace.shared.activateFileViewerSelecting([file]) } }
                    Button("返回谱面预览"){ m.closeMovie(); m.status="就绪" }
                } else if m.source != nil {
                    Toggle("保持谱面流速",isOn:Binding(get:{m.keepNoteSpeed && !m.externalPreview},
                                                     set:{m.keepNoteSpeed=$0}))
                        .toggleStyle(.switch).controlSize(.small).fixedSize()
                        .disabled(m.busy || m.externalPreview)
                        .help(m.externalPreview ? "外部视频只能跟随倍速" : "开启后，变速练习时拍击和触摸保持设定流速。关闭后，音符跟着歌曲一起变速。预览和导出都生效。")
                    exportSpeedControl
                    Button(m.isExcerpt ? "试听片段" : "试听 8 秒"){m.export(test:true)}
                        .help("按导出倍速试听，片段模式从所选起点开始，最多 8 秒")
                        .disabled(m.estimatedDuration==nil || m.busy || m.problem || m.info?.ready != true)
                    Button(m.isExcerpt ? "导出片段" : "导出整曲"){m.export(test:false)}.buttonStyle(.borderedProminent)
                        .disabled(m.estimatedDuration==nil || m.busy || m.problem || m.info?.ready != true)
                }
            }.controlSize(.large)
        }.padding(24)
    }
    var body:some View {
        Group {
            if m.fullScreenPreview {
                FullScreenPreview(m:m)
            } else {
                HStack(spacing:0){ settings;preview }
            }
        }.background(deepest).foregroundColor(.white)
            .onReceive(NotificationCenter.default.publisher(for:NSWindow.didExitFullScreenNotification)){note in
                if let window=note.object as? NSWindow {m.windowLeftFullScreen(window)}
            }
            .preferredColorScheme(.dark).tint(accent)
            .frame(minWidth:1040,idealWidth:1140,minHeight:738,idealHeight:782)
            .onChange(of:m.exportSpeedText){_ in m.rateChanged()}
            .onChange(of:m.rangeStart){_ in m.pauseLive()}
            .onChange(of:m.rangeEnd){_ in m.pauseLive()}
            .onAppear{
                NSApplication.shared.activate(ignoringOtherApps:true)
                if !m.started {
                    m.started=true
                    m.restoreSession()
                    m.refreshLibrary()
                }
            }.onReceive(NotificationCenter.default.publisher(for:NSApplication.didBecomeActiveNotification)){_ in
                if m.started {m.refreshLibrary()}
            }
    }
}
