# 第三方代码和素材

Mai Rhythm Studio 是独立的社区项目，与 SEGA 及下列项目无隶属关系。原创代码和文档采用 [GPL-3.0-only](LICENSE)。第三方代码、字体和谱面沿用各自的许可证。

## 仓库内的文件

| 来源 | 用途 | 许可 |
|---|---|---|
| [TeamMajdata / MajdataPlay 6d25b0b](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b) | 音符动作、滑条路径与谱面变速，见[文件清单](majdata/upstream/SOURCE.json)及[接入说明](majdata/README.md) | [GPL v3](majdata/upstream/LICENSE) |
| [落雪 / maimai-chart-engine](https://github.com/Lxns-Network/maimai-prober-frontend/blob/031dc81a662cd56c77a199fa84e220b5d54f76c3/packages/maimai-chart-engine/src/core/timing/slideAppearance.ts#L18-L32) | Lxns-Network，2026。将 21 档 SLIDE 亮轨时机的计算移植到 [speed.py](studio/speed.py) | [MIT](studio/LXNS-LICENSE.txt) |
| [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch/tree/88061fd4eda56a2353c5d65c74aa3f4ccf76f9da) | Geraint Luff / Signalsmith Audio Ltd.，2022。变速不变调 | [MIT](studio/native/tempo/LICENSE.txt) |
| [Signalsmith Linear](https://github.com/Signalsmith-Audio/linear/tree/7bb1c8f36794d6980080ce817c91f8da8fe56a66) | Signalsmith Audio，2025。FFT 和 STFT 头文件 | [MIT](studio/native/tempo/signalsmith-linear/LICENSE.txt) |
| [Source Code Pro](https://github.com/adobe-fonts/source-code-pro) | Adobe，2023。未修改的常规字重字体，保留字体名 Source | [SIL OFL 1.1](studio/fonts/OFL.md) |
| [And Revive The Melody](https://github.com/chika3742/majdata-charts/tree/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody) | chika3742，2022。仅含 Simai 谱面，授权不含歌曲、录音和曲绘 | [MIT](examples/And-Revive/LICENSE.md) |

2026 年 12 月 20 日，本项目为 MajdataPlay 增加了离屏渲染适配。上游源文件保留原样。[bind.py](majdata/bind.py) 在构建时提取方法，C# 适配器接管 Unity 场景状态和计时，通过 C 接口提供逐帧查询。再分发时请保留对应源码、修改说明和许可证。

## 构建和运行依赖

- 桌面应用使用 Apple 命令行工具提供的 Python。构建时通过 [Microsoft .NET SDK](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [NuGet 锁定的依赖](majdata/packages.lock.json) 编译 NativeAOT 库。见 [.NET 许可](studio/native/DOTNET-LICENSE.txt)及[第三方声明](studio/native/DOTNET-NOTICES.txt)。
- [Python 依赖](requirements.txt)包括 [NumPy](https://github.com/numpy/numpy)、[Pillow](https://github.com/python-pillow/Pillow)、[skia-python](https://github.com/kyamagu/skia-python)、[pybind11](https://github.com/pybind/pybind11) 和 [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)。应用内的运行库许可证保存在 `Contents/Resources/Engine/lib`。
- 本地构建默认使用 imageio-ffmpeg 提供的 FFmpeg。[v1.2.0 发布包](https://github.com/ESOU666/mai-rhythm-studio/releases/tag/v1.2.0)通过独立进程调用 [FFmpeg 7.1.6](https://ffmpeg.org/)，编译时启用了 [x264 c24e06c](https://github.com/mirror/x264/tree/c24e06c2e184345ceb33eb20a15d1024d9fd3497)，采用 GPL-2.0-or-later。配置和许可原文位于 `Contents/Resources/Engine/licenses`。
- [编码工具源码包](https://github.com/ESOU666/mai-rhythm-studio/releases/download/v1.2.0/Mai-Rhythm-Studio-v1.2.0-codec-source.zip)包含 FFmpeg、x264、pkgconf 的原始源码包和[构建脚本](tools/build_ffmpeg.sh)。解压后进入含 `codec-source` 的目录，执行 `bash build_ffmpeg.sh`。回到项目根目录，设置 `MAI_RELEASE_MEDIA` 指向刚才的目录，再运行 `bash 准备环境.command`，即可将编译好的 FFmpeg 打进应用。

## 外部资源与参考

粉色星星头参考了 [Web mai Chart X 的选图规则](https://github.com/Susuy0725/web-mai-chart-x/blob/f41bd8b26c02716c75bf1c2c0f7b5d3a3f0869ae/Scripts/render/simaiRenderer.js#L1161-L1167)，兼容它的粉色星星头文件名。皮肤缺少专用贴图时，应用会从普通 TAP 贴图取色。

预备拍参考了 MajdataPlay 的[拍数读取](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/GamePlayManager.cs#L809-L815)和[打拍时机](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/NoteControllers/NoteAudioManager.cs#L459-L505)。本项目另支持用首小节拍数补全缺失的 `&clock_count`，也可以手选拍数。

[《系ぎて》实机截图](docs/tsunagite.png)仅用于展示软件界面。截图中的曲绘、皮肤等素材归各自权利人所有。应用不附带 KuruMai 或 MajdataPlay 的皮肤、音效、歌曲和曲绘。

[KuruMai 素材说明](https://github.com/owenliu0924/KuruMai/blob/775bf9dd296c808e906a70842bce6fcc308a4106/docs/CREDITS.md)将这套素材限定为个人本地使用。[iNote 许可说明](https://adxdls.saop.cc/license)区分目录数据与谱面、音频、曲绘的授权。公开成片前请确认所用素材允许发布。

节奏解析布局参考了 [minspu 的视频](https://www.bilibili.com/video/BV16ptw6VE5c)，制片流程参考了 [MajdataView](https://github.com/TeamMajdata/MajdataView) 和 [Simai 记谱规则](https://w.atwiki.jp/simai/pages/1002.html)。项目不含参考视频、音频或按单曲对齐视频的设置。
