import AppKit
import Foundation

// Tests only. Dispatch local key events to an offscreen window without
// activating the studio or changing the system's volume.
private final class TestWindow:NSWindow {
    override var isKeyWindow:Bool {true}
}

@main struct PreviewTransportTests {
    @MainActor static func main() throws {
        NSApplication.shared.setActivationPolicy(.prohibited)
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
        let notes=String(repeating:"1,2,3,4,5,6,7,8,",count:6)
        try ("&title=Keyboard\n&lv_5=12\n&inote_5=(120){4}"+notes+"E").write(to:file,atomically:true,encoding:.utf8)
        let m=StudioModel(engine:engine)
        defer {m.clean();try? fm.removeItem(at:dir)}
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
        if ProcessInfo.processInfo.environment["MAI_SETUP_ONLY"]=="1" {return}
        let next=CommandLine.arguments.count>2 ? URL(fileURLWithPath:CommandLine.arguments[2]) : file
        m.editChart(next)
        m.closeChart()
        cleared()
        m.editChart(file)
        wait("opening"){m.canPlay && m.hasFrame}
        precondition(m.info?.title=="Keyboard")
        let window=TestWindow(contentRect:NSRect(x:0,y:0,width:320,height:180),styleMask:.borderless,
                              backing:.buffered,defer:false)
        let monitor=MonitorView(frame:.zero)
        monitor.onStep={m.stepPreview($0,repeating:$1)}
        window.contentView!.addSubview(monitor)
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
        monitor.focusPreview()
        precondition(monitor.handleArrow(left) && m.time==0)
        NSApp.sendEvent(right)
        precondition(m.time==1,"Right arrow must reach the preview through AppKit")
        NSApp.sendEvent(right)
        NSApp.sendEvent(left)
        wait("paused arrows"){m.surface.last?.time==1}
        precondition(m.time==1 && !m.playing)
        print("Paused and text-focus checks passed")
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
        m.export(test:true)
        m.closeChart()
        precondition(m.source != nil && m.encoding)
        wait("excerpt"){m.player != nil}
        m.closeChart()
        cleared()
        precondition(fm.fileExists(atPath:next.path))
        print("Close during load, playback, re-open and preview checks passed")
    }
}
