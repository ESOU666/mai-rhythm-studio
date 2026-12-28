import SwiftUI
import AppKit

final class MainDelegate:NSObject,NSApplicationDelegate {
    let model=StudioModel()
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationWillTerminate(_ notification:Notification) {
        model.saveSession()
        model.clean()
    }
}

@main struct RhythmStudio:App {
    @NSApplicationDelegateAdaptor(MainDelegate.self) var delegate
    var body:some Scene{
        Window("Mai Rhythm Studio",id:"studio"){Studio(m:delegate.model)}
            .defaultSize(width:1140,height:782)
            .commands {
                CommandGroup(replacing: .appInfo) {
                    Button("关于 Mai Rhythm Studio") {
                        let bundle = Bundle.main
                        let version = bundle.url(forResource:"VERSION",withExtension:nil)
                            .flatMap { try? String(contentsOf:$0,encoding:.utf8) }?
                            .trimmingCharacters(in:.whitespacesAndNewlines)
                        let options: [NSApplication.AboutPanelOptionKey: Any] =
                            version.map { [.applicationVersion: "v"+$0] } ?? [:]
                        NSApp.orderFrontStandardAboutPanel(options:options)
                    }
                }
            }
    }
}
