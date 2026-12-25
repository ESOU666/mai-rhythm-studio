# Mai Rhythm Studio

**Simai chart analysis and video export for Apple Silicon Macs · v1.0.0-beta.1**

[中文](README.md) · [Get charts, skins and sounds](RESOURCES.en.md) · [Command line](docs/CLI.md) · [Changelog](CHANGELOG.md) · [Development](CONTRIBUTING.md)

Follow note motion on a circular playfield alongside a rhythm strip. Inspect subdivisions, segment positions, effective BPM and upcoming changes. Loop a difficult passage, slow it down with pitch preservation, or export it as an MP4. Analysis, playback and export run locally.

![Choose a library or open one song on the welcome screen](docs/welcome.png)

## Build on macOS

This beta ships as source. It has been tested on an Apple Silicon Mac running macOS 15.5 with Python 3.9 from Apple Command Line Tools. The desktop interface is in Chinese. Intel Macs, Windows and Linux desktop builds are untested.

1. Use **Code → Download ZIP** and extract the project, or clone this repository.
2. Open Terminal in the directory containing `准备环境.command`. If Command Line Tools are missing, run `xcode-select --install` and complete the installation.
3. Run the following command, then double-click **Mai Rhythm Studio.app** in that directory.

```sh
bash 准备环境.command
```

The first build downloads Python wheels and NuGet packages. If the pinned .NET 10 SDK is unavailable, setup checks the SHA-512 of Microsoft's Apple Silicon SDK package before extracting it into your user cache. The script rebuilds the existing copy of the app in the project directory. Store your library separately. See [build and test details](CONTRIBUTING.md).

## Try it

1. Choose **导入谱面** and open [examples/And-Revive/maidata.txt](examples/And-Revive/maidata.txt). Master contains 1,124 notes. Statistics work without a skin, music or hit samples.
2. For playback, click **设置资源目录…**, create or select a root directory, and follow the [resource guide](RESOURCES.en.md). Add a compatible skin. To proceed without hit samples, choose **关闭击打音效**.
3. Put single-song folders or ZIP-based ADX files in **Songs**. Refresh with **曲库与资源 → 刷新曲库**. Select a chart and difficulty. Direct imports open files in place.
4. Choose **整曲** for a whole song or **片段** for an excerpt. A 15-second interval at 0.75× produces 20 seconds of video. The end is exclusive. The app verifies the decoded frame count before completing the export.

To try the analysis tools after setup, run these commands from the project directory.

```sh
.venv/bin/python make.py examples/And-Revive -d 5 --info
.venv/bin/python make.py examples/And-Revive -d 5 --analysis analysis
```

## Controls

| Control | Behavior |
|---|---|
| Space, ←, → | Play or pause, step back or forward one chart second. Click the preview to leave a text field |
| 节奏解析 / 谱面近景 | Rhythm analysis with a horizontal strip, or an enlarged playfield with per-type lanes |
| 流速 | TAP and TOUCH independently default to 7.00, adjustable in 0.25 steps |
| 播放 / 导出倍速 | Playback and export speed, 0.25× to 4×. Independent of note travel |
| 预览 | 720p or 1080p, 30 / 60 / 120 fps. Actual rate depends on hardware and display |
| 导出设置 | Independently set MP4 resolution and frame rate, H.264 with AAC |
| 关闭谱面 | Close the chart and keep files and library settings |

The default clock starts at the beginning of the track, preserving the intro. Real-time playback follows audio. Exports render each frame offline so a slow preview does not drop frames from the file.

## Implementation and rights

[SwiftUI, AppKit and Metal](mac/) handle the interface and display. [Python and Skia](studio/) handle parsing, audio mixing and compositing. The [MajdataPlay adapter](majdata/README.md) drives motion and [Signalsmith](studio/native/tempo/) handles tempo. [minspu's videos](https://www.bilibili.com/video/BV16ptw6VE5c) inspired the analysis layout. No reference footage, cabinet inputs or score judging are included.

[GPL-3.0-only](LICENSE) applies to project code. See [third-party notices](THIRD_PARTY.md) for the example chart, font, upstream source and individual terms. The source archive contains no game skins, hit samples, song recordings, jackets or rendered videos. Check the rights in each input before sharing output. This community project is unaffiliated with SEGA.
