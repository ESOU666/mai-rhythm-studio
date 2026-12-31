# Mai Rhythm Studio

**Simai 谱面节奏分析与视频制作 · macOS / Apple Silicon · v1.2.0**

[谱面、皮肤与音效下载](RESOURCES.md) · [命令行和标注](docs/CLI.md) · [更新记录](CHANGELOG.md)

![《系ぎて》Re:Master 第 69 段，粉色星星头、TAP 和青色滑条同屏，底部显示分音](docs/tsunagite.png)

*《系ぎて》Re:Master · 2:25.340。开启「粉色星星头」后，星星头和普通 TAP 同色。底部节奏条依次标出 16 分、8 分、4 分和 32 分。*

## 下载 Mac 应用

[下载 v1.2.0 · Apple 芯片 Mac](https://github.com/ESOU666/mai-rhythm-studio/releases/download/v1.2.0/Mai-Rhythm-Studio-v1.2.0-macOS-arm64.zip) · [发布页](https://github.com/ESOU666/mai-rhythm-studio/releases/tag/v1.2.0)

解压后将 **Mai Rhythm Studio.app** 拖到「应用程序」。练习谱、皮肤和音效的下载与放置方法见[资源指南](RESOURCES.md)。

应用包适用于 Apple Silicon 和 macOS 14 或更高版本，已在 macOS 15.5 上测试。运行时使用 Apple 命令行工具提供的 Python 3.9。可在终端用 `/usr/bin/python3 -V` 查看版本。缺少工具时运行 `xcode-select --install`，若版本不同请从源码构建。应用界面为中文。

应用未使用 Developer ID 签名，也未经 Apple 公证。首次打开时若提示无法验证开发者，可参考 [Apple 的说明](https://support.apple.com/zh-cn/102445)。

## 从源码构建

1. 从 GitHub 选择 **Code → Download ZIP** 并解压，或用 Git 克隆本仓库。
2. 在终端进入含 `准备环境.command` 的项目目录。若还没安装 Apple 命令行工具，先执行 `xcode-select --install` 并等安装完成。
3. 运行下方命令。成功后双击同目录的 **Mai Rhythm Studio.app**。

```sh
bash 准备环境.command
```

首次构建会联网下载 Python 依赖、NuGet 包和 .NET 10 SDK。重新构建会替换项目目录里的旧版应用，曲库独立保存。

## 先试一首

![首次使用时选择曲库或直接导入谱面](docs/welcome.png)

- **只做分析**。点击「导入谱面」，选择 [examples/And-Revive/maidata.txt](examples/And-Revive/maidata.txt)，切到 Master。应读到 1,124 个音符。此步骤不需要皮肤、音效或原曲。
- **谱面预览**。选择「设置资源目录…」，在文稿中新建或选中 `simai-song-packs`。按[资源指南](RESOURCES.md)放置皮肤和击打音效，在「曲库与资源」刷新。缺音效时也可选择「关闭击打音效」。
- **导入自己的歌**。把含 `maidata.txt` 的单曲文件夹、单曲 ADX 或 ZIP 放到 `Songs/`。曲目可直接从曲库选择。临时导入不会复制文件。原曲和曲绘需另备。
- **导出**。选择「整曲」或「片段」。例如原谱 1:20 至 1:35 在 0.75× 下生成约 20 秒视频。

没有皮肤时也可以直接获取结构化数据。以下两个命令在上面的构建完成后即可运行。

```sh
.venv/bin/python make.py examples/And-Revive -d 5 --info
.venv/bin/python make.py examples/And-Revive -d 5 --analysis analysis
```

## 播放与制作

| 操作 | 效果 |
|---|---|
| 空格、←、→ | 播放或暂停、回退 1 秒、前进 1 秒。输入框聚焦时先点预览画面 |
| 预备拍 | 默认跟谱，按开场 BPM 打拍。前奏不够长时，先打完再进歌。可以手选拍数、固定放在曲前或关闭 |
| 开场信息 | 打预备拍时显示曲绘、曲名、曲师、谱师、开场 BPM 和等级，右上角显示 SSS+ 容错。第一颗音符进场前，中央信息会淡出 |
| 区间循环 | 点「起」「止」或按 `[`、`]` 标记两端。按 `L` 开关循环，点 × 或按反斜杠清除标记 |
| 导出练习段 | 标完起止点后点「用作导出片段」。单独设置循环不会改动导出范围 |
| 全屏预览 | 点进度条最右侧的全屏按钮。移动鼠标调出播放控件，按 Esc 返回 |
| 谱面过滤 | 点下方的 TAP、HOLD 等物量数字切换显示，右键可单独看一类。播放条上的过滤按钮还能隐藏引导线和击打特效 |
| 粉色星星头 | 在「谱面皮肤」下方勾选，蓝色星星头就会变成普通 TAP 的粉色。黄星、绝赞和滑动的星星保留原色。预览和导出都生效 |
| SSS+容错 | 点「总计」或看片尾，查看 TAP GREAT 和 BREAK 50 落的扣分、折合粉数和最多能出几个整粉 |
| 节奏解析 | 同屏显示谱面预览、分段、分音、等效 BPM、下次变速和横向节奏条 |
| 谱面近景 | 放大谱面预览，分行查看 TAP、HOLD、TOUCH、SLIDE、BREAK |
| 流速 | TAP 和 TOUCH 默认 7.00，各自按 0.25 调整。底栏速度单独设置 |
| 星星流速 | −1.0 到 +1.0，每档 0.1，默认 +0。负数提前亮轨，正数推迟亮轨，起滑和收尾时间不变 |
| 播放与导出倍速 | 0.25× 至 4×，变速时保留原曲音高。循环练习可选择起止时间 |
| 保持谱面流速 | 默认关闭，音符跟着歌曲一起变速。开启后，即使放慢到 0.75×，设为 7.00 的拍击和触摸仍按 7.00 出现。预览、试听和导出都生效 |
| 右上角预览 | 720p 或 1080p，30 / 60 / 120 fps。播放时显示实测帧率 |
| 左侧导出设置 | 独立选择分辨率和帧率，生成 H.264 / AAC MP4 |
| 退出与恢复 | 直接退出，下次会打开上次的谱面，恢复难度、进度、起止点、流速和过滤设置，停在暂停状态。点「关闭谱面」后再退出，下次从空工程开始 |

过滤跟随预览和导出，保留原曲、键音和全谱物量。星星头算 TAP，滑条算 SLIDE，触摸长按算 HOLD，绝赞单独算 BREAK。外部确认视频无法拆开过滤。

SSS+ 按其余判定全满计算。例如白系容错折合 49.5 粉，单出 TAP GREAT 最多 49 个。50 落扣分是 100 落的一半。[世嘉的 BREAK 计分说明](https://maimai.sega.jp/news/2019-08-07/) · [单键扣分算法](https://github.com/Diving-Fish/mai-bot/blob/master/src/plugins/maimaidx.py#L233-L248)

整曲保留前奏和空拍。预备拍只在整曲预览和整曲导出时响，区间循环、导出片段和纯原曲音轨都不带预备拍。实时预览受屏幕和系统负载影响，画面跟随音频时钟。导出按设定帧率逐帧渲染，不会录入预览期间的跳帧。

想省电可以把右上角预览调到 720p / 60 fps，导出仍可选 1080p / 120 fps。窗口最小化或被完全遮住时只播声音。暂停 10 秒后会释放辅助渲染进程，关闭谱面会清理临时解压的曲包。

## 实现与许可

[SwiftUI、AppKit 和 Metal](mac/) 负责桌面交互和画面呈现。[Python 和 Skia](studio/) 解析、混音并合成图层。[MajdataPlay 离屏适配器](majdata/README.md) 提供音符动作，[Signalsmith](studio/native/tempo/) 处理变速。节奏解析的布局思路受到 [minspu 作品](https://www.bilibili.com/video/BV16ptw6VE5c)启发，不含参考视频。应用不提供机台输入或成绩判定。

项目采用 [GPL-3.0-only](LICENSE)。[第三方清单](THIRD_PARTY.md)列明上游代码、字体、练习谱及各自条款。公开源码不含游戏皮肤、击打音效、歌曲录音、曲绘或成片。此为独立社区项目，与 SEGA 无隶属或赞助关系。
