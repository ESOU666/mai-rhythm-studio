import AppKit
import Foundation
import Metal

// Tests only. Dispatch local key events to an offscreen window without
// activating the studio or changing the system's volume.
private final class TestWindow:NSWindow {
    override var isKeyWindow:Bool {true}
    var covered=false
    override var occlusionState:NSWindow.OcclusionState {covered ? [] : [.visible]}
    var fullScreenRequests=0
    override func toggleFullScreen(_ sender:Any?) {fullScreenRequests+=1}
}

@main struct PreviewTransportTests {
    @MainActor static func main() throws {
        NSApplication.shared.setActivationPolicy(.prohibited)
        let heads=(0..<25).map{10_000+$0*25}
        let dense=PreviewDensity(heads:heads,approach:0.63)
        precondition(dense.bursts.count==1)
        precondition(!dense.isBusy(at:8,speed:1) && dense.isBusy(at:8,speed:2))
        precondition(dense.isBusy(at:9.95,speed:1) && !dense.isBusy(at:10.5,speed:1))
        precondition(PreviewDensity(heads:heads,approach:0.4).bursts.isEmpty)
        precondition(PreviewDensity(heads:heads,approach:0.63,height:720).bursts.isEmpty)
        let loop=LoopClock(lower:3.125,from:3.207,to:3.504,rate:0.73)
        precondition(loop.time(sample:0,from:3.207,rate:0.73)==3.207)
        precondition(loop.time(sample:loop.first-1,from:3.207,rate:0.73)<3.504)
        precondition(loop.time(sample:loop.first+10000*loop.period,from:3.207,rate:0.73)==3.125)
        // Replay uneven callback spacing, genuine drift and a long pause.
        var clock=PreviewFrameClock(after:546)
        let samples=[547.565,548.9925,549.5675,550.57]
        precondition(samples.map{clock.advance(to:$0)} == [547,548,549,550])
        precondition(clock.advance(to:552.1)==551)
        precondition(clock.advance(to:553.1)==553)
        precondition(clock.advance(to:560.98)==561)
        precondition(clock.advance(to:561.0)==562)
        precondition(clock.advance(to:562.0)==562)
        precondition(clock.advance(to:563.0)==563)
        let fm=FileManager.default
        let app=URL(fileURLWithPath:CommandLine.arguments[1])
        let engine=app.appendingPathComponent("Contents/Resources/Engine")
        let dir=fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at:dir,withIntermediateDirectories:true)
        let file=dir.appendingPathComponent("maidata.txt")
        let notes=String(repeating:"1,2,3-7[4:1],4,5,6,7,8,",count:6)
        try ("&title=Keyboard\n&lv_5=12\n&inote_5=(120){4}"+notes+"E").write(to:file,atomically:true,encoding:.utf8)
        let suite="studio.tests."+UUID().uuidString
        let prefs=UserDefaults(suiteName:suite)!
        defer {prefs.removePersistentDomain(forName:suite)}
        let m=StudioModel(engine:engine,preferences:prefs)
        defer {m.clean();try? fm.removeItem(at:dir)}
        // Full-screen playback must still track the clock while its progress
        // bar is hidden, without redrawing that bar or the whole editor.
        m.playhead.visible=false
        m.time=1.25
        precondition(m.playhead.displayed==0 && m.time==1.25)
        m.playhead.visible=true
        precondition(m.playhead.displayed==m.time)
        m.time=0
        m.library=ResourceLibrary(root:dir)
        let fixture=ProcessInfo.processInfo.environment["MAI_TEST_LIBRARY"].map{URL(fileURLWithPath:$0,isDirectory:true)}
        m.muted=true
        m.previewHeight=720
        m.previewFPS=60
        m.exportSpeedText="0.75"
        func wait(_ label:String,until predicate:()->Bool) {
            let timeout=Date().addingTimeInterval(15)
            while !predicate() && Date()<timeout && !m.problem {
                RunLoop.main.run(until:Date().addingTimeInterval(0.01))
            }
            precondition(predicate() && !m.problem,"\(label) failed: \(m.status), t=\(m.time)")
        }
        func cleared(){
            precondition(m.source==nil && m.info==nil && !m.hasFrame && !m.canPlay && !m.busy)
            precondition(m.time==0 && !m.isExcerpt && !m.repeatPlayback && !m.playing)
            precondition(m.player==nil && m.surface.last==nil && m.process==nil)
            precondition(!m.fullScreenPreview && m.slideDelay==nil)
            precondition(!m.practice.hasPoint && m.hiddenElements==0)
            precondition(m.countIn=="auto" && m.clockCount==nil)
            precondition(m.muted && m.previewHeight==720 && m.previewFPS==60)
            precondition(!m.stepPreview(1))
        }
        cleared()
        // Exercise the first import with no bundled skin or sounds in public builds.
        let compatibility=dir.appendingPathComponent("compat.txt")
        try "&title=Compatibility\n&inote_6=(120){4}3/b,1,E".write(to:compatibility,atomically:true,encoding:.utf8)
        m.editChart(compatibility)
        let strictDeadline=Date().addingTimeInterval(15)
        while m.busy && Date()<strictDeadline {
            RunLoop.main.run(until:Date().addingTimeInterval(0.01))
        }
        precondition(m.problem && !m.busy && m.info==nil)
        m.strict=false
        m.analyze()
        wait("compatibility JSON"){m.info != nil && !m.busy}
        precondition(m.info?.warnings.isEmpty==false && m.difficulty==6)
        if let fixture {
            let external=ResourceLibrary(root:fixture)
            precondition(external.skin != nil && external.sounds != nil)
            if !fm.fileExists(atPath:engine.appendingPathComponent("studio/assets/Skins/default").path) {
                precondition(m.info?.needsSkin==true && !m.hasFrame && !m.canPlay)
                m.skin=external.skin
                m.analyze()
                wait("external skin"){m.hasFrame && !m.busy}
                if !fm.fileExists(atPath:engine.appendingPathComponent("studio/assets/SFX").path) {
                    precondition(m.info?.needsSounds==true && !m.canPlay)
                    m.hitVolume=0
                    m.volumeChanged(false)
                    wait("continue without sounds"){m.canPlay}
                    m.hitVolume=1
                }
            }
            m.skin=nil
            m.library=external
            m.analyze()
            wait("external resources"){m.canPlay && m.hasFrame}
            precondition(m.info?.ready==true)
        } else if m.info?.ready==false {
            preconditionFailure("Set MAI_TEST_LIBRARY to a directory prepared by tests/fixtures/media.py")
        }
        print("Compatibility and resource setup checks passed")
        m.closeChart()
        cleared()
        if let bank=m.library.sounds,fixture != nil {
            // Only this test's copy has a clock sample. Old banks must still open.
            let sounds=dir.appendingPathComponent("clock-bank",isDirectory:true)
            try fm.copyItem(at:bank,to:sounds)
            let click=sounds.appendingPathComponent("answer_clock.wav")
            if !fm.fileExists(atPath:click.path) {
                try fm.copyItem(at:sounds.appendingPathComponent("answer.wav"),to:click)
            }
            let opening=dir.appendingPathComponent("opening.txt")
            try "&clock_count=3\n&inote_5=(120){4}1,2,3,4,E".write(to:opening,atomically:true,encoding:.utf8)
            m.sounds=sounds
            m.editChart(opening)
            wait("three-beat count-in"){m.canPlay && m.hasFrame}
            precondition(m.info?.clock_count==3 && m.info?.clock_bpm==120)
            precondition(m.time == -1.5 && m.surface.last?.time == -1.5)
            if ProcessInfo.processInfo.environment["MAI_SETUP_ONLY"] != "1" {
                m.playLive()
                wait("counting in"){m.playing && m.time > -1.35}
                m.pauseLive()
                let paused=m.time
                precondition(paused<0)
                m.playLive()
                wait("resume during count-in"){m.time>paused+0.08}
                wait("cross music zero"){m.time>0.05}
                m.pauseLive()
                m.restartLive()
                wait("replay count-in"){m.surface.last?.time == -1.5}
                m.isExcerpt=true;m.rangeStart="0";m.rangeEnd="0.7"
                m.playLive()
                precondition(m.time==0)
                wait("excerpt skips count-in"){m.time>0.05}
                m.pauseLive()
                m.isExcerpt=false
            }
            m.seekChanged(0)
            precondition(m.time == -1.5)
            m.setCountIn("before",beats:6)
            wait("override beats"){m.canPlay && m.info?.pre_roll_seconds==3}
            precondition(m.args().contains("--clock-count") && m.args().contains("--count-in"))
            m.saveSession()
            var legacy=try JSONSerialization.jsonObject(with:prefs.data(forKey:ChartSession.key)!) as! [String:Any]
            legacy.removeValue(forKey:"countIn")
            legacy.removeValue(forKey:"clockCount")
            let previous=try JSONDecoder().decode(ChartSession.self,from:JSONSerialization.data(withJSONObject:legacy))
            precondition(previous.clockCount==nil && previous.countIn==nil)
            let saved=StudioModel(engine:engine,preferences:prefs)
            saved.library=m.library
            saved.restoreSession()
            wait("restore count-in"){saved.canPlay && saved.hasFrame}
            precondition(saved.time == -3 && saved.countIn=="before" && saved.clockCount==6)
            saved.closeChart();saved.clean()
            m.setCountIn("off",beats:nil)
            wait("disable count-in"){m.canPlay && m.time==0 && m.info?.pre_roll_seconds==0}
            let gap=dir.appendingPathComponent("gap.txt")
            try "&title=Opening\n&lv_5=14+\n&inote_5=(120),,,,{4}1b,2,3,4,E".write(to:gap,atomically:true,encoding:.utf8)
            m.editChart(gap)
            wait("opening cards"){m.canPlay && m.time==0 && m.hasFrame}
            precondition(m.strict && m.info?.warnings.isEmpty==true)
            let intro=m.surface.last!.rgba
            precondition(m.info?.metadata["level"]=="14+")
            m.setExcerpt(true)
            wait("clip omits cards"){m.surface.last!.rgba != intro}
            let bare=m.surface.last!.rgba
            m.setExcerpt(false)
            wait("restored opening cards"){m.surface.last!.rgba==intro}
            m.markLoop(true);m.seekChanged(0.5);m.markLoop(false)
            wait("loop omits cards"){m.time==0 && m.surface.last!.rgba==bare}
            m.clearLoop()
            wait("clearing loop restores cards"){m.surface.last!.rgba==intro}
            m.setCountIn("off",beats:nil)
            wait("disabled clock omits cards"){m.canPlay && m.surface.last?.rgba==bare}
            m.closeChart();m.sounds=nil
            cleared()
            print("Count-in timing, transport and session checks passed")
        }
        let next=CommandLine.arguments.count>2 ? URL(fileURLWithPath:CommandLine.arguments[2]) : file
        m.editChart(next)
        m.closeChart()
        cleared()
        m.editChart(file)
        wait("opening"){m.canPlay && m.hasFrame}
        precondition(m.info?.title=="Keyboard")
        let window=TestWindow(contentRect:NSRect(x:0,y:0,width:320,height:180),styleMask:.borderless,
                              backing:.buffered,defer:false)
        let monitor=MonitorView(frame:window.contentView!.bounds)
        monitor.onStep={m.stepPreview($0,repeating:$1)}
        monitor.onPracticeKey=m.practiceKey
        window.contentView!.addSubview(monitor)
        m.surface.view=monitor
        precondition(!m.keepNoteSpeed && m.activeNoteRate==1 && m.activeSlideDelay==0)
        m.seekChanged(0.8)
        wait("unlocked frame"){m.surface.last?.time==0.8}
        let unlocked=m.surface.last!.rgba
        precondition(!m.pinkStarHeads && !m.args().contains("--pink-star-heads"))
        prefs.set(true,forKey:"studio.redStarHeads")
        let previousColor=StudioModel(engine:engine,preferences:prefs)
        precondition(previousColor.pinkStarHeads)
        previousColor.clean()
        m.pinkStarHeads=true
        wait("pink slide head"){m.surface.last!.rgba != unlocked}
        precondition(m.args().contains("--pink-star-heads") && m.time==0.8 && !m.playing)
        m.pinkStarHeads=false
        wait("original slide head"){m.surface.last!.rgba==unlocked}
        precondition(m.surface.last!.drawableSize(for:CGSize(width:3456,height:1944))==CGSize(width:1280,height:720))
        precondition(m.surface.last!.drawableSize(for:CGSize(width:960,height:540))==CGSize(width:960,height:540))
        if let texture=m.surface.last?.texture {
            precondition(texture.width==1280 && texture.height==720)
            if let storage=texture.buffer {
                let bytes=1280*720*4*6
                precondition(storage.length>=bytes && storage.length-bytes<Int(getpagesize()))
            }
            var readback=Data(count:unlocked.count)
            readback.withUnsafeMutableBytes {
                texture.getBytes($0.baseAddress!,bytesPerRow:1280*4,
                                 from:MTLRegionMake2D(0,0,1280,720),mipmapLevel:0)
            }
            precondition(readback==unlocked,"Metal must see the exact worker frame")
        }
        m.keepNoteSpeed=true
        wait("paused lock"){m.surface.last!.rgba != unlocked}
        precondition(m.activeNoteRate==0.75 && m.args().contains("--keep-note-speed"))
        m.slideDelay=1;m.refreshMotion()
        let locked=m.surface.last!.rgba
        wait("late slide"){m.surface.last!.rgba != locked}
        let late=m.surface.last!.rgba
        m.slideDelay = -1;m.refreshMotion()
        wait("early slide"){m.surface.last!.rgba != late}
        precondition(m.args().contains("--slide-delay") && m.time==0.8 && !m.playing)
        m.toggleFullScreenPreview()
        precondition(m.fullScreenPreview && window.fullScreenRequests==1)
        m.windowLeftFullScreen(window)
        precondition(!m.fullScreenPreview && window.fullScreenRequests==1 && m.time==0.8)
        m.slideDelay=nil;m.refreshMotion()
        m.keepNoteSpeed=false
        wait("restore motion"){m.surface.last!.rgba==unlocked}
        m.setHidden(ChartElement.noteMask)
        wait("hidden while paused"){m.surface.last!.rgba != unlocked}
        precondition(m.info?.counts.total==54 && m.time==0.8)
        m.setHidden(0)
        wait("unhide without reload"){m.surface.last!.rgba==unlocked}
        m.seekChanged(1.25);m.markLoop(false)
        m.seekChanged(1.25);m.markLoop(true)
        precondition(m.practice.range==nil)
        m.seekChanged(1.75);m.markLoop(true)
        precondition(m.practice.active==(1.25..<1.75))
        precondition(!m.isExcerpt && m.selectedRange==nil)
        m.copyLoopToExcerpt()
        precondition(m.selectedRange==m.practice.active)
        m.setHidden(ChartElement.touch.rawValue)
        m.pinkStarHeads=true
        m.seekChanged(1.625)
        m.saveSession()
        let restored=StudioModel(engine:engine,preferences:prefs)
        restored.library=m.library
        restored.restoreSession()
        wait("restored chart"){restored.canPlay && restored.hasFrame}
        precondition(restored.surface.last?.time==1.625 && !restored.playing)
        precondition(restored.source==file && restored.practice==m.practice && restored.isExcerpt)
        precondition(restored.exportSpeed==0.75 && restored.muted && restored.previewHeight==720)
        precondition(restored.hiddenElements==ChartElement.touch.rawValue && restored.pinkStarHeads)
        restored.closeChart()
        restored.saveSession()
        restored.restoreSession()
        precondition(restored.source==nil && prefs.data(forKey:ChartSession.key)==nil)
        restored.clean()
        m.pinkStarHeads=false
        m.clearLoop();m.setHidden(0);m.isExcerpt=false
        m.seekChanged(0)
        wait("reset paused preview"){m.surface.last?.time==0}
        print("Shared frames, paused rate, slide and full-screen checks passed")
        if ProcessInfo.processInfo.environment["MAI_SETUP_ONLY"]=="1" {m.closeChart();return}
        monitor.focusPreview()
        func key(_ code:UInt16,modifiers:NSEvent.ModifierFlags=[.numericPad,.function])->NSEvent {
            let text=code==123 ? "\u{f702}" : "\u{f703}"
            return NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:modifiers,
                  timestamp:ProcessInfo.processInfo.systemUptime,windowNumber:window.windowNumber,
                  context:nil,characters:text,charactersIgnoringModifiers:text,isARepeat:false,keyCode:code)!
        }
        let left=key(123),right=key(124)
        precondition(!monitor.handleArrow(key(124,modifiers:[.command])))
        let text=NSTextView(frame:.zero)
        window.contentView!.addSubview(text)
        precondition(window.makeFirstResponder(text))
        precondition(!monitor.handleArrow(right) && m.time==0)
        precondition(!monitor.handleArrow(key(33,modifiers:[])) && !m.practice.hasPoint)
        monitor.focusPreview()
        precondition(monitor.handleArrow(left) && m.time==0)
        NSApp.sendEvent(right)
        precondition(m.time==1,"Right arrow must reach the preview through AppKit")
        NSApp.sendEvent(right)
        NSApp.sendEvent(left)
        wait("paused arrows"){m.surface.last?.time==1}
        precondition(m.time==1 && !m.playing)
        print("Paused and text-focus checks passed")
        NSApp.sendEvent(key(33,modifiers:[]))
        m.seekChanged(1.24)
        NSApp.sendEvent(key(30,modifiers:[]))
        precondition(m.practice.active==(1..<1.24))
        m.playLive()
        var previous=m.time
        var wraps=0
        wait("loop playback"){
            precondition(m.playing && m.time>=1 && m.time<1.24)
            if m.time<previous {wraps+=1}
            previous=m.time
            return wraps>=3
        }
        precondition(m.surface.last!.time>=1 && m.surface.last!.time<1.24)
        m.setHidden(ChartElement.tap.rawValue)
        precondition(m.playing)
        NSApp.sendEvent(key(37,modifiers:[]))
        wait("loop disabled"){m.playing && m.time>1.26}
        precondition(m.practice.active==nil && m.practice.range != nil)
        NSApp.sendEvent(key(37,modifiers:[]))
        wait("loop enabled"){m.playing && m.time>1.03 && m.time<1.24}
        NSApp.sendEvent(key(42,modifiers:[]))
        precondition(!m.practice.hasPoint && m.playing)
        m.pauseLive()
        m.setHidden(0)
        print("Practice loop, hot filters and shortcut checks passed")
        m.isExcerpt=true
        m.rangeStart="1.5";m.rangeEnd="3.25"
        m.seekChanged(1.75)
        NSApp.sendEvent(left)
        precondition(m.time==1.5)
        NSApp.sendEvent(right)
        precondition(m.time==2.5)
        NSApp.sendEvent(right)
        precondition(m.time==3.25 && !m.playing)
        m.isExcerpt=false
        m.seekChanged(2)
        m.playLive()
        wait("play"){m.playing && m.time>2.05}
        let change=m.time
        m.keepNoteSpeed=true
        for level in [0.2,0.3,0.4,0.6] {
            m.slideDelay=level
            m.refreshMotion()
        }
        m.toggleFullScreenPreview()
        m.pinkStarHeads=true
        // SwiftUI replaces the view during the transition. Bind its new
        // layer before it has a window, then lay it out during playback.
        let fullView=MonitorView(frame:.zero)
        m.surface.view=fullView
        fullView.show(m.surface.last!)
        window.contentView!.addSubview(fullView)
        fullView.frame=window.contentView!.bounds
        fullView.layoutSubtreeIfNeeded()
        wait("live motion"){m.time>change+0.12 && (m.surface.last?.time ?? 0)>change+0.08}
        precondition(m.playing && m.fullScreenPreview && m.time<change+0.6)
        precondition(fullView.current?.time==m.surface.last?.time)
        m.pinkStarHeads=false
        precondition(m.playing)
        m.exitFullScreenPreview()
        m.surface.view=monitor
        fullView.removeFromSuperview()
        monitor.focusPreview()
        precondition(m.playing && !m.fullScreenPreview)
        window.covered=true
        let hiddenAt=m.time
        wait("covered audio clock"){m.time>hiddenAt+0.12}
        let coveredFrame=m.surface.last?.time
        wait("covered audio advances"){m.time>hiddenAt+0.36}
        precondition(m.surface.last?.time==coveredFrame)
        window.covered=false
        wait("uncovered resync"){(m.surface.last?.time ?? 0)>hiddenAt+0.36}
        precondition(abs(m.surface.last!.time-m.time)<0.15 && m.playing)
        let t=m.time
        NSApp.sendEvent(right)
        precondition(m.playing && m.time>=t+0.999 && m.time<t+1.25)
        let after=m.time
        wait("audio and video seek"){m.time>after+0.07 && (m.surface.last?.time ?? 0)>after}
        let before=m.time
        NSApp.sendEvent(left)
        precondition(m.playing && m.time>=before-1.001 && m.time<before-0.75)
        for _ in 0..<4 {m.stepPreview(1,repeating:true)}
        let target=m.time
        wait("held arrow"){m.playing && m.time>target+0.07 && (m.surface.last?.time ?? 0)>target}
        m.pauseLive()
        m.isExcerpt=true;m.rangeStart="1.5";m.rangeEnd="3.25"
        m.repeatPlayback=true
        m.seekChanged(2.8)
        m.playLive()
        m.stepPreview(1)
        wait("end clamp"){m.surface.last?.time==3.25}
        precondition(m.time==3.25 && !m.playing)
        print("Playing, repeat and range checks passed")
        m.playLive()
        m.stepPreview(1,repeating:true)
        m.closeChart()
        cleared()
        RunLoop.main.run(until:Date().addingTimeInterval(0.18))
        cleared()
        monitor.removeFromSuperview()
        if CommandLine.arguments.count>2 {
            m.library=ResourceLibrary(root:next.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent())
        }
        m.previewHeight=1080;m.previewFPS=120
        m.editChart(next)
        wait("reopen"){m.canPlay && m.hasFrame}
        precondition(m.source==next && m.time==0 && m.surface.last?.time==0)
        m.exportSpeedText="1.50"
        m.playLive()
        wait("reopened playback"){m.time>0.05}
        let old=m.time
        m.stepPreview(1)
        precondition(m.playing && m.time>=old+0.999 && m.time<old+1.35)
        wait("reopened seek"){m.time>old+1.10 && (m.surface.last?.time ?? 0)>old+1}
        m.closeChart()
        precondition(!m.playing && !m.hasFrame && m.surface.last==nil && m.source==nil)
        m.previewHeight=720;m.previewFPS=60
        m.editChart(next)
        wait("reopen after playback"){m.canPlay}
        m.isExcerpt=true;m.rangeStart="0";m.rangeEnd="0.35"
        m.slideDelay=0.4;m.refreshMotion()
        m.setHidden(ChartElement.touch.rawValue)
        m.export(test:true)
        precondition(m.process?.arguments?.contains("--hide")==true && m.process?.arguments?.contains("touch")==true)
        precondition(m.process?.arguments?.contains("--keep-note-speed")==true)
        precondition(m.process?.arguments?.contains("--slide-delay")==true)
        m.closeChart()
        precondition(m.source != nil && m.encoding)
        wait("excerpt"){m.player != nil}
        m.closeChart()
        cleared()
        precondition(fm.fileExists(atPath:next.path))
        print("Close during load, playback, re-open and preview checks passed")
    }
}
