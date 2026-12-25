# Mai Rhythm Studio

在 Mac 上看舞萌谱面、拆手序。导入 Simai 谱面就能查物量，配好皮肤还能导出谱面确认视频。

[下载 v1.0.0 · Apple Silicon](https://github.com/ESOU666/mai-rhythm-studio/releases/download/v1.0.0/Mai-Rhythm-Studio-v1.0.0-macOS-arm64.zip) · [找谱、装皮肤和音效](RESOURCES.md) · [更新记录](CHANGELOG.md)

![《系ぎて》白谱实机截图，左侧是流速设置，右侧是谱面确认，下方是节奏条](docs/tsunagite.png)

《系ぎて》白谱 2:32 这串是 **177.6 BPM 的 32 分**，手速相当于 **355.2 BPM 的 16 分**。再过 3.7 秒，BPM 就降到 78.8。

## 看分音，拆手序

一串交互是 16 分还是 24 分？看「节奏解析」底下的数字。碰到变速，圆盘右边会显示下一个 BPM 和倒计时。

想看清星星头拍完要等多久才起滑，切到「谱面近景」放大圆盘，把那几秒放慢到 0.75 倍循环看。

| 想调什么 | 改哪一项 |
|---|---|
| Note 跑得快慢 | 拍击流速、触摸流速，默认都是 7.00，每档 0.25 |
| 歌和谱一起放慢 | 播放 / 导出倍速，支持 0.25× 到 4×，不变调 |
| 底下节奏条的速度 | 底栏滚速 |

空格播放或暂停，← 后退 1 秒，→ 前进 1 秒。刚填完时间的话，先点一下预览画面。

## 第一次用

解压下载的 ZIP，把 **Mai Rhythm Studio.app** 拖进「应用程序」。需要 Apple 芯片的 Mac、macOS 14 或更高版本，以及 Apple 命令行工具自带的 Python 3.9。已在 macOS 15.5 上测试。

1. 点「设置资源目录…」，新建或选中一个文件夹，比如 `simai-song-packs`。程序会自动建好下面几个目录。
2. 按[下载与放置说明](RESOURCES.md)放好曲包、皮肤和音效。暂时没有音效就点「关闭击打音效」。
3. 在右上角「曲库与资源」里选歌，左侧切难度。刚加的歌没出现，点「刷新曲库」就行，不用重启。

| 目录 | 放什么 |
|---|---|
| `Songs/` | 单曲 ADX、ZIP，或含 `maidata.txt` 的单曲文件夹 |
| `Skins/skin/` | 默认 Note 皮肤 |
| `sounds/sfx/` | 默认击打音效 |
| `Exports/` | 默认导出的视频 |

临时看一首，直接点「导入谱面」，文件不会复制进曲库。还没下曲包的话，可以先用[示例谱](examples/And-Revive/maidata.txt)试一下。紫谱（MASTER）物量 1124，不带原曲。

<details>
<summary>首次启动界面和打不开时的处理方法</summary>

![首次启动时可以设置资源目录或直接导入谱面](docs/welcome.png)

- 在终端运行 `/usr/bin/python3 -V` 查看版本。缺少命令行工具时，运行 `xcode-select --install`。如果 Python 版本不同，可以试试[从源码构建](#从源码构建)。
- 这个版本未用 Developer ID 签名，也未经 Apple 公证。若系统提示无法验证开发者，确认下载来源可信后，可按 [Apple 的说明](https://support.apple.com/zh-cn/102445)打开。

</details>

## 选段循环和导出

选「片段」，拖到难点前一两拍，点「设为起点」。再拖到这段结束，点「设为终点」。点进度条右边的循环按钮，按空格播放。

**播放和导出共用一个倍速。** 比如选原曲 1:20 到 1:35，用 0.75× 导出，成片就是 20 秒。要出原速视频，记得先调回 1×。

- 「导出整曲」从原曲 0 秒开始，保留前奏和空拍。
- 右上角调预览，左侧调导出。MP4 最高支持 1080p 120 fps。导出时逐帧渲染，预览卡顿不会录进视频。
- 在「曲库与资源」里可以打开或更改默认导出目录。

## 从源码构建

下载[源码](https://github.com/ESOU666/mai-rhythm-studio/archive/refs/heads/main.zip)并解压，在项目根目录打开终端，运行以下命令。首次构建需要联网下载依赖，完成后双击同目录的 **Mai Rhythm Studio.app**。

```sh
bash 准备环境.command
```

批量导出、手动标扫键和伪双押、改拍号等用法见[命令行与手工标注](docs/CLI.md)。

## 致谢

节奏条和分音显示参考了 [minspu 的节奏解析视频](https://www.bilibili.com/video/BV16ptw6VE5c)。音符和滑条动作沿用 [MajdataPlay 的实现](majdata/README.md)，变速用的是 [Signalsmith Stretch](studio/native/tempo/)。

本项目与 SEGA 无隶属关系。代码采用 [GPL-3.0-only](LICENSE)，其他素材及依赖见[第三方声明](THIRD_PARTY.md)。歌曲、曲绘、皮肤和音效需自行准备。
