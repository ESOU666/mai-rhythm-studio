import Foundation

// Standalone Foundation test. Use an isolated preference domain and temporary
// directories to simulate a removable volume without touching the user's disk.
@main struct VideoDestinationTests {
    static func main() throws {
        let fm=FileManager.default
        let domain="test.mairhythm."+UUID().uuidString
        let defaults=UserDefaults(suiteName:domain)!
        let root=fm.temporaryDirectory.appendingPathComponent(domain,isDirectory:true)
        try fm.createDirectory(at:root,withIntermediateDirectories:false)
        defer {
            defaults.removePersistentDomain(forName:domain)
            try? fm.removeItem(at:root)
        }
        let library=ResourceLibrary(root:root)
        let app=root.appendingPathComponent("Apps/Mai Rhythm Studio.app")
        let sibling=root.appendingPathComponent("simai-song-packs",isDirectory:true)
        try fm.createDirectory(at:sibling,withIntermediateDirectories:false)
        precondition(ResourceLibrary.locate(app:app,defaults:defaults)==sibling)
        let selected=root.appendingPathComponent("资源测试",isDirectory:true)
        try fm.createDirectory(at:selected,withIntermediateDirectories:false)
        let fresh=try ResourceLibrary.prepare(selected,defaults:defaults)
        precondition(fresh.hasSongsFolder && fresh.skin==nil && fresh.sounds==nil)
        precondition([fresh.songs,fresh.skinFolder,fresh.soundFolder,fresh.exports].allSatisfy(ResourceLibrary.isDirectory))
        let tap=fresh.skinFolder.appendingPathComponent("TapSkins/tap.png")
        try fm.createDirectory(at:tap.deletingLastPathComponent(),withIntermediateDirectories:false)
        try Data([1]).write(to:tap)
        try Data([2]).write(to:fresh.soundFolder.appendingPathComponent("tap_perfect.wav"))
        let repeatSetup=try ResourceLibrary.prepare(fresh.songs,defaults:defaults)
        precondition(repeatSetup.skin==fresh.skinFolder && repeatSetup.sounds==fresh.soundFolder)
        let preserved=try Data(contentsOf:tap)
        precondition(preserved==Data([1]))
        try Data([3]).write(to:sibling.appendingPathComponent("Skins"))
        do {
            _=try ResourceLibrary.prepare(sibling,defaults:defaults)
            preconditionFailure("A file conflicts with Skins")
        } catch {
            precondition(!fm.fileExists(atPath:sibling.appendingPathComponent("Songs").path))
            precondition(ResourceLibrary.locate(app:app,defaults:defaults).path==selected.path)
        }
        print("External library setup checks passed")
        func lookup()->VideoDestination { VideoDestination(library:library,defaults:defaults) }
        let local=library.exports
        let external=root.appendingPathComponent("SD card/谱面节奏解析",isDirectory:true)
        precondition(lookup().directory==local && lookup().message==nil)
        VideoDestination.set(external,defaults:defaults)
        precondition(lookup().directory==local && lookup().message != nil)
        precondition(!fm.fileExists(atPath:external.path))
        try fm.createDirectory(at:external,withIntermediateDirectories:true)
        precondition(lookup().directory==external && lookup().message==nil)
        try fm.removeItem(at:external)
        precondition(lookup().directory==local && lookup().preferred==external)
        try fm.createDirectory(at:external,withIntermediateDirectories:false)
        precondition(lookup().directory==external)
        VideoDestination.set(nil,defaults:defaults)
        precondition(lookup().directory==local && lookup().preferred==nil)
        try fm.removeItem(at:local)
        try Data().write(to:local)
        precondition(lookup().directory==nil && lookup().message != nil)
        print("Video destination tests passed")
    }
}
