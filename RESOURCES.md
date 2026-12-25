# 下载与放置说明

[English](RESOURCES.en.md) · Mai Rhythm Studio

只想查看难度、音符数和节奏统计时，直接导入谱面即可。播放圆盘需要皮肤。想听击打音效时，再添加音效包。歌曲、曲绘和游戏素材不随公开源码分发，应用不会自动联网下载。

## 第一次使用

1. 在欢迎页点击「设置资源目录…」，也可用「曲库与资源 → 设置资源目录…」。选择或新建一个长期存放素材的文件夹，例如文稿里的 `simai-song-packs`。请选择**根目录**，不要选里面的 `Songs`。
2. 程序会补齐以下目录并保留已有文件。下载素材后，按下表放置。Finder 提示替换文件夹时，请先备份已有素材。
3. 回到「曲库与资源 → 刷新曲库」，打开一首歌，选择难度后按空格播放。已经打开的谱面可关闭后重新导入。无需重启。

| 资源 | 在资源根目录下的位置 | 验证方法 |
|---|---|---|
| 单曲包 | `Songs/曲名.adx` 或 `Songs/曲名.zip` | 一个包只含一首歌，一个 maidata.txt |
| 解压的谱面 | `Songs/曲名/maidata.txt` | 可选的 track.mp3 和 bg.jpg 与它同级 |
| 默认皮肤 | `Skins/skin/` | 打开能看到 TapSkins/tap.png |
| 默认音效 | `sounds/sfx/` | 打开能看到 tap_perfect.wav |
| 导出视频 | `Exports/` | 可在应用里另设默认目录 |

## 谱面去哪里找

- **先试一首**。公开源码自带 [And Revive The Melody 的作者原谱](https://github.com/chika3742/majdata-charts/tree/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody)。在应用中选「导入谱面」，打开源码里的 `examples/And-Revive/maidata.txt`。也可[直接下载这份 maidata.txt](https://raw.githubusercontent.com/chika3742/majdata-charts/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody/maidata.txt)，放在 `Songs/And-Revive/`。只有谱面，未附原曲。更多作品见[作者的下载说明](https://github.com/chika3742/majdata-charts#ダウンロード方法--how-to-download)。
- **自制谱**。可从 [Majdata.net](https://majdata.net/) 或[创作者公开的曲谱仓库](https://github.com/SulfurYang/maimai-Fanmade-Charts)查找作者提供的 Simai 文件。下载前核对格式和使用条件。
- **按曲名或 ID 查单曲包**。在 [iNote 谱面资源](https://adxdls.saop.cc/) 搜索，打开曲目页并选择单曲 ADX。例如 [PANDORA PARADOXXX](https://adxdls.saop.cc/charts/834)、[系ぎて](https://adxdls.saop.cc/charts/11663)、[Latent Kingdom](https://adxdls.saop.cc/charts/11612)、[raputa](https://adxdls.saop.cc/charts/11662)。导入后在「难度」确认版本。不同谱源可能没有相同的 Re:MASTER。社区目录不保证与特定本地曲包相同。[iNote 许可与来源](https://adxdls.saop.cc/license)将目录元数据与音频、曲绘、谱面等文件的权利分开说明。

只导入你有权使用的资源。网页可访问不代表可以重新发布原文件或含其内容的视频。原曲和曲绘请从作者或权利人提供的渠道取得。应用支持 ZIP 格式的 AstroDX 单曲 ADX，不能读取同名的音频编码文件或多曲合集。

## 本机验证过的 KuruMai 皮肤和击打音效

[项目与版本 775bf9d](https://github.com/owenliu0924/KuruMai/tree/775bf9dd296c808e906a70842bce6fcc308a4106) · [素材使用说明](https://github.com/owenliu0924/KuruMai/blob/775bf9dd296c808e906a70842bce6fcc308a4106/docs/CREDITS.md)

**上游将这组图案和音效限定为个人本地使用，要求不要发布或再分发。** 它们不属于本工程的 GPL 代码。不要将其打包到仓库、应用或公开样片。计划公开成片时，请另选允许发布的皮肤、音效及歌曲素材。这组资源没有经过机台原版认证。

在符合上述使用条件的前提下，可从项目页选择 Code → Download ZIP，或[下载已核对版本的源代码 ZIP](https://github.com/owenliu0924/KuruMai/archive/775bf9dd296c808e906a70842bce6fcc308a4106.zip)。解压一次，进入 `KuruMai-…/public/`，无需运行 KuruMai、安装 Node.js 或启动服务器。

| 从解压目录复制 | 放到资源库 |
|---|---|
| `public/skin/` **里面的全部文件和子目录** | `Skins/skin/` |
| `public/sfx/` **里面的全部文件** | `sounds/sfx/` |

不要再套一层 `skin/skin` 或 `sfx/sfx`。同包的 `skin-deluxe` 只有部分图案，不适合单独选择。也不要在皮肤选择器中直接打开整份仓库 ZIP，里面有多套素材。如果不想更换现有默认值，可以直接在左侧「谱面皮肤」和「击打音效」分别选择解压后的两个目录。

## 其他皮肤和音效

- 可以使用自制或获准使用的 MajdataPlay 格式皮肤。目录参考 [MajdataPlay · StreamingAssets](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/StreamingAssets)。在授权范围内取得对应版本后，分别选择 `Assets/StreamingAssets/Skins/default` 和 `Assets/StreamingAssets/SFX`，或将其内容放入上表的默认位置。可只在左侧切换，保留原有默认库。另见[上游许可说明](https://github.com/TeamMajdata/MajdataPlay#license-and-asset-rights)。
- 可替换的击打采样包括 `answer`、`tap_perfect`、`tap_ex`、`break_tap`、`break`、`touch`、`touch_hold_riser`、`touch_hanabi`、`slide`、`slide_break_start`、`slide_break_slide`。支持 WAV、FLAC、OGG、MP3、M4A。缺少当前谱需要的声音时按提示补齐，或点「关闭击打音效」。
- 解压歌曲时，音频文件名为 `track.mp3`，也支持同名 OGG、FLAC、WAV、M4A。曲绘为 `bg.png`、`bg.jpg`、`cover.png` 或 `cover.jpg`。外部确认视频可选用 `chart.mp4` 或 `chart.mov`，会替换节奏解析布局中的圆盘。
- 新歌未出现时请检查是否多套了一层目录、是否为单曲包、是否放到了当前选中的资源目录。在「曲库与资源」刷新即可。直接导入只打开文件，不会复制到曲库。
