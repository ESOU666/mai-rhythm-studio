# Code, attribution and media rights

Mai Rhythm Studio is an independent Simai visualization editor. It is unaffiliated with SEGA and the upstream projects. The original project code and documentation are released under [GPL-3.0-only](LICENSE). Third-party notices remain in effect. The [v1.0.0 release](https://github.com/ESOU666/mai-rhythm-studio/releases/tag/v1.0.0) provides the app, the corresponding project source and a separate codec source archive.

## Included materials

| Work | Included files and use | Terms |
|---|---|---|
| [TeamMajdata/MajdataPlay 6d25b0b](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b) | [Pinned C# sources and hashes](majdata/upstream/SOURCE.json) for note motion and slide geometry. [Integration notes](majdata/README.md) describe the adapter and modifications. | [GPL v3](majdata/upstream/LICENSE) |
| [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch/tree/88061fd4eda56a2353c5d65c74aa3f4ccf76f9da) | Geraint Luff / Signalsmith Audio Ltd., 2022. C++ pitch-preserving tempo adaptation. | [MIT](studio/native/tempo/LICENSE.txt) |
| [Signalsmith Linear](https://github.com/Signalsmith-Audio/linear/tree/7bb1c8f36794d6980080ce817c91f8da8fe56a66) | Signalsmith Audio, 2025. FFT and STFT headers. | [MIT](studio/native/tempo/signalsmith-linear/LICENSE.txt) |
| [Source Code Pro](https://github.com/adobe-fonts/source-code-pro) | Adobe, 2023. Unmodified regular font, reserved name Source. | [SIL OFL 1.1](studio/fonts/OFL.md) |
| [And Revive The Melody](https://github.com/chika3742/majdata-charts/tree/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody) | chika3742, 2022. Simai notation only. No music, artwork or recording rights are granted by this example. | [MIT](examples/And-Revive/LICENSE.md) |

On 2026-12-20 the project adapted MajdataPlay for offline rendering. The pinned files remain unmodified. [bind.py](majdata/bind.py) extracts method bodies into new classes at build time. The adjacent C# adapter replaces Unity state and timing with deterministic time queries and a C ABI. The generated output can be reproduced with [these build instructions](majdata/README.md). Retain the corresponding sources, modification notices and license when redistributing covered work.

## Build-time downloads and local binaries

The setup command uses the [Microsoft .NET SDK](https://dotnet.microsoft.com/download/dotnet/10.0) and restores [locked packages](majdata/packages.lock.json) from NuGet for NativeAOT. See the [.NET license](studio/native/DOTNET-LICENSE.txt) and [third-party notices](studio/native/DOTNET-NOTICES.txt). Compilation also uses Apple Command Line Tools.

Python wheels are installed from [requirements.txt](requirements.txt). Upstream projects include [NumPy](https://github.com/numpy/numpy), [Pillow](https://github.com/python-pillow/Pillow), [skia-python](https://github.com/kyamagu/skia-python), [pybind11](https://github.com/pybind/pybind11) and [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg). The runtime packages retain their license files under `Contents/Resources/Engine/lib`. The app uses the Python interpreter supplied by Apple Command Line Tools.

Regular local builds use the FFmpeg executable supplied by imageio-ffmpeg. The distributed macOS archive includes a separate [FFmpeg 7.1.6](https://ffmpeg.org/) command built with [x264 c24e06c](https://github.com/mirror/x264/tree/c24e06c2e184345ceb33eb20a15d1024d9fd3497) under GPL-2.0-or-later. The app invokes it as a subprocess. Configuration and license texts are under `Contents/Resources/Engine/licenses`. The companion [codec source archive](https://github.com/ESOU666/mai-rhythm-studio/releases/download/v1.0.0/Mai-Rhythm-Studio-v1.0.0-codec-source.zip) supplies the unmodified source archives, pkgconf build tool and [build script](tools/build_ffmpeg.sh). See [release build instructions](CONTRIBUTING.md).

## External material

The [系ぎて screenshot](docs/tsunagite.png) illustrates the editor with user-supplied resources. Rights in the depicted artwork and skin remain with their respective owners. The screenshot is for documentation. The app contains no copies of these resource files.

The editor reads user-selected assets. It does not redistribute KuruMai, MajdataPlay skins, game sound banks, songs, jackets or recordings. [KuruMai credits](https://github.com/owenliu0924/KuruMai/blob/775bf9dd296c808e906a70842bce6fcc308a4106/docs/CREDITS.md) restrict its kit to local personal use. The [iNote chart directory](https://adxdls.saop.cc/license) distinguishes metadata from the materials it indexes. Check rights for each input before publishing output.

Layout research was informed by [minspu's rhythm analysis videos](https://www.bilibili.com/video/BV16ptw6VE5c). [MajdataView](https://github.com/TeamMajdata/MajdataView) and the [Simai notation reference](https://w.atwiki.jp/simai/pages/1002.html) informed the workflow. No reference footage, audio or per-song video alignment settings are included.
