# Mai Rhythm Studio

**Simai 谱面节奏分析与视频制作 · macOS / Apple Silicon · v1.0.0**

[English](README.en.md) · [谱面、皮肤与音效下载](RESOURCES.md) · [命令行和标注](docs/CLI.md) · [更新记录](CHANGELOG.md) · [参与开发](CONTRIBUTING.md)

打开一首歌，观察圆盘上的音符和底部节奏条如何对应。遇到难读的段落，可以循环、减速，或导出指定区间的 MP4。分析、预览和导出在本机完成。

![Mai Rhythm Studio 实机截图，系ぎて Re:Master 第 75 段的圆盘、分音和变速倒计时](docs/tsunagite.png)

*《系ぎて》Re:Master · 第 75 段。当前为 177.6 BPM 的三十二分音符，击打间隔相当于 355.2 BPM 的十六分音符。*

## 下载 Mac 应用

从 [v1.0.0 发布页](https://github.com/ESOU666/mai-rhythm-studio/releases/tag/v1.0.0) 下载 **Mai-Rhythm-Studio-v1.0.0-macOS-arm64.zip**，解压后将 **Mai Rhythm Studio.app** 拖到「应用程序」。[资源指南](RESOURCES.md)列出了练习谱、皮肤和音效的下载与放置方法。

应用包适用于 Apple Silicon 和 macOS 14 或更高版本，已在 macOS 15.5 上测试。运行时使用 Apple 命令行工具提供的 Python 3.9。可在终端用 `/usr/bin/python3 -V` 查看版本。缺少工具时运行 `xcode-select --install`，若版本不同请从源码构建。应用界面为中文。

此包采用本地临时签名，未使用 Developer ID 签名或经 Apple 公证。如果系统提示无法验证开发者，请先核对发布页的 SHA-256，确认来源可信后按 [Apple 的打开说明](https://support.apple.com/zh-cn/102445)操作。

## 从源码构建

1. 从 GitHub 选择 **Code → Download ZIP** 并解压，或用 Git 克隆本仓库。
2. 在终端进入含 `准备环境.command` 的项目目录。若还没安装 Apple 命令行工具，先执行 `xcode-select --install` 并等安装完成。
3. 运行下方命令。成功后双击同目录的 **Mai Rhythm Studio.app**。

```sh
bash 准备环境.command
```

首次构建需联网获取 Python 依赖、NuGet 包和 .NET 10 SDK。如果系统中没有锁定的 SDK，脚本会下载微软提供的 Apple Silicon 版本，校验 SHA-512 后解压到用户缓存。无需管理员权限。安装脚本会重建本目录中同一应用的旧版本，资源库独立保存。详见[构建和测试](CONTRIBUTING.md)。

## 先试一首

![首次使用时选择曲库或直接导入谱面](docs/welcome.png)

- **只做分析**。点击「导入谱面」，选择 [examples/And-Revive/maidata.txt](examples/And-Revive/maidata.txt)，切到 Master。应读到 1,124 个音符。此步骤不需要皮肤、音效或原曲。
- **预览圆盘**。选择「设置资源目录…」，在文稿中新建或选中 `simai-song-packs`。按[资源指南](RESOURCES.md)放置皮肤和击打音效，在「曲库与资源」刷新。缺音效时也可选择「关闭击打音效」。
- **导入自己的歌**。把含 `maidata.txt` 的单曲文件夹、单曲 ADX 或 ZIP 放到 `Songs/`。曲目可直接从曲库选择。临时导入不会复制文件。原曲和曲绘需另备。
- **导出**。选择「整曲」或「片段」。例如原谱 1:20 至 1:35 在 0.75× 下生成约 20 秒视频。结束时刻不包括在片段中。程序写入新文件，并在完成前解码核对帧数。

没有皮肤时也可以直接获取结构化数据。以下两个命令在上面的构建完成后即可运行。

```sh
.venv/bin/python make.py examples/And-Revive -d 5 --info
.venv/bin/python make.py examples/And-Revive -d 5 --analysis analysis
```

## 播放与制作

| 操作 | 效果 |
|---|---|
| 空格、←、→ | 播放或暂停、回退 1 秒、前进 1 秒。输入框聚焦时先点预览画面 |
| 节奏解析 | 同屏显示圆盘、分段、分音、等效 BPM、下次变速和横向节奏条 |
| 谱面近景 | 放大圆盘，分行查看 TAP、HOLD、TOUCH、SLIDE、BREAK |
| 流速 | TAP 和 TOUCH 默认 7.00，各自按 0.25 调整。底栏速度单独设置 |
| 播放与导出倍速 | 0.25× 至 4×，变速时保留原曲音高。循环练习可选择起止时间 |
| 右上角预览 | 720p 或 1080p，30 / 60 / 120 fps。播放时显示实测帧率 |
| 左侧导出设置 | 独立选择分辨率和帧率，生成 H.264 / AAC MP4 |
| 关闭谱面 | 回到空工程，保留文件和曲库设置 |

默认从原曲零秒开始，保留前奏和空拍。实时预览受屏幕和系统负载影响，画面跟随音频时钟。导出按设定帧率逐帧渲染，不会录入预览期间的跳帧。

## 实现与许可

[SwiftUI、AppKit 和 Metal](mac/) 负责桌面交互和画面呈现。[Python 和 Skia](studio/) 解析、混音并合成图层。[MajdataPlay 离屏适配器](majdata/README.md) 提供音符动作，[Signalsmith](studio/native/tempo/) 处理变速。节奏解析的布局思路受到 [minspu 作品](https://www.bilibili.com/video/BV16ptw6VE5c)启发，不含参考视频。应用不提供机台输入或成绩判定。

项目采用 [GPL-3.0-only](LICENSE)。[第三方清单](THIRD_PARTY.md)列明上游代码、字体、练习谱及各自条款。公开源码不含游戏皮肤、击打音效、歌曲录音、曲绘或成片。分享视频前请核实所有素材的使用范围。此为独立社区项目，与 SEGA 无隶属或赞助关系。
