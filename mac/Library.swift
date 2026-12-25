import Foundation

struct SongCatalog: Decodable {
    struct Song: Decodable, Identifiable {
        let title: String
        let code: String
        let path: String
        var id: String { path }
        var url: URL { URL(fileURLWithPath:path) }
    }
    var songs: [Song] = []
    var skipped: [String] = []

    static func read(root:URL, engine:URL) throws -> SongCatalog {
        let p=Process(), pipe=Pipe()
        p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        p.currentDirectoryURL=engine
        p.arguments=["-s","-B","-m","studio.catalog",root.path]
        var env=ProcessInfo.processInfo.environment
        env["PYTHONPATH"]=engine.appendingPathComponent("lib").path
        p.environment=env
        p.standardOutput=pipe
        try p.run()
        let data=pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard p.terminationStatus==0 else { throw CocoaError(.fileReadUnknown) }
        return try JSONDecoder().decode(SongCatalog.self,from:data)
    }
}

struct ResourceLibrary {
    let root:URL
    let skin:URL?
    let sounds:URL?
    let hasSongsFolder:Bool
    var songs:URL { root.appendingPathComponent("Songs",isDirectory:true) }
    var exports:URL { root.appendingPathComponent("Exports",isDirectory:true) }
    var skins:URL { root.appendingPathComponent("Skins",isDirectory:true) }
    var banks:URL { root.appendingPathComponent("sounds",isDirectory:true) }
    var skinFolder:URL { skins.appendingPathComponent("skin",isDirectory:true) }
    var soundFolder:URL { banks.appendingPathComponent("sfx",isDirectory:true) }
    static let preference="localResourceLibrary"
    static func isDirectory(_ url:URL)->Bool {
        var dir:ObjCBool=false
        return FileManager.default.fileExists(atPath:url.path,isDirectory:&dir) && dir.boolValue
    }
    static func locate(app:URL,defaults:UserDefaults = .standard) -> URL {
        if let url=defaults.url(forKey:preference) { return url }
        let folder=app.deletingLastPathComponent()
        for base in [folder,folder.deletingLastPathComponent()] {
            let sibling=base.appendingPathComponent("simai-song-packs",isDirectory:true)
            if isDirectory(sibling) { return sibling }
        }
        return FileManager.default.urls(for:.documentDirectory,in:.userDomainMask)[0]
            .appendingPathComponent("simai-song-packs",isDirectory:true)
    }

    // Only the explicit setup action creates folders. A disconnected volume
    // or a conflicting file must never replace the saved library preference.
    static func prepare(_ selected:URL,defaults:UserDefaults = .standard) throws -> ResourceLibrary {
        let root=selected.lastPathComponent=="Songs" ? selected.deletingLastPathComponent() : selected
        let library=ResourceLibrary(root:root)
        let fm=FileManager.default
        guard isDirectory(root) else { throw CocoaError(.fileNoSuchFile) }
        let dirs=[library.songs,library.skins,library.skinFolder,library.banks,library.soundFolder,library.exports]
        for url in dirs where fm.fileExists(atPath:url.path) && !isDirectory(url) {
            throw CocoaError(.fileWriteFileExists,userInfo:[NSFilePathErrorKey:url.path])
        }
        for url in dirs where !isDirectory(url) {
            try fm.createDirectory(at:url,withIntermediateDirectories:false)
        }
        defaults.set(root,forKey:preference)
        return ResourceLibrary(root:root)
    }
    init(root:URL) {
        self.root=root
        hasSongsFolder=Self.isDirectory(root.appendingPathComponent("Songs"))
        func installed(_ dirs:[String],_ tests:[String]) -> URL? {
            dirs.map{root.appendingPathComponent($0,isDirectory:true)}.first{ folder in
                tests.contains{FileManager.default.isReadableFile(atPath:folder.appendingPathComponent($0).path)}
            }
        }
        skin=installed(["Skins/skin","Skins/KuruMai/public/skin","Skins/default"],["TapSkins/tap.png"])
        sounds=installed(["sounds/sfx","Skins/KuruMai/public/sfx"],["wav","flac","ogg","mp3","m4a"].map{"tap_perfect."+$0})
    }
}

// Store the preference per Mac, outside the source tree and the song library.
// Recheck the volume at each export so reconnecting a drive needs no restart.
struct VideoDestination {
    static let key="videoExportDirectory"
    let preferred:URL?
    let directory:URL?

    init(library:ResourceLibrary,defaults:UserDefaults = .standard) {
        let fm=FileManager.default
        func usable(_ url:URL)->Bool {
            var isDirectory:ObjCBool=false
            return fm.fileExists(atPath:url.path,isDirectory:&isDirectory)
                && isDirectory.boolValue && fm.isWritableFile(atPath:url.path)
        }
        if let path=defaults.string(forKey:Self.key),path.hasPrefix("/") {
            let custom=URL(fileURLWithPath:path,isDirectory:true)
            preferred=custom
            if usable(custom) {directory=custom;return}
        } else {preferred=nil}
        let local=library.exports
        if !fm.fileExists(atPath:local.path) && usable(library.root) {
            try? fm.createDirectory(at:local,withIntermediateDirectories:false)
        }
        directory=usable(local) ? local : nil
    }

    var message:String? {
        if directory==nil {return "导出目录不可用，请选择一个可写的文件夹。"}
        if let preferred,preferred != directory {
            return "默认目录不可用，本次打开曲库的 Exports。原设置已保留。"
        }
        return nil
    }

    static func set(_ url:URL?,defaults:UserDefaults = .standard) {
        if let url {defaults.set(url.path,forKey:key)}
        else {defaults.removeObject(forKey:key)}
    }
}

// Watch directory entries only. Reading an archive's chart happens on the
// background queue, never in the display link or the audio callback.
final class LibraryWatcher {
    private var sources=[DispatchSourceFileSystemObject]()
    private var pending:DispatchWorkItem?
    func observe(_ library:ResourceLibrary, changed:@escaping ()->Void) {
        sources.forEach{$0.cancel()}
        sources.removeAll()
        for url in [library.root,library.songs,library.skins,library.banks,library.skinFolder,
                    library.skinFolder.appendingPathComponent("TapSkins"),library.soundFolder] {
            let fd=open(url.path,O_EVTONLY)
            guard fd>=0 else { continue }
            let src=DispatchSource.makeFileSystemObjectSource(fileDescriptor:fd,
                eventMask:[.write,.delete,.rename],queue:.main)
            src.setEventHandler { [weak self] in
                self?.pending?.cancel()
                let work=DispatchWorkItem(block:changed)
                self?.pending=work
                DispatchQueue.main.asyncAfter(deadline:.now()+0.5,execute:work)
            }
            src.setCancelHandler{close(fd)}
            src.resume()
            sources.append(src)
        }
    }
    deinit {
        pending?.cancel()
        sources.forEach{$0.cancel()}
    }
}
