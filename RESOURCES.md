# 谱面、皮肤和击打音效

[返回项目首页](https://github.com/ESOU666/mai-rhythm-studio#readme)

看物量只要一份 `maidata.txt`。看谱面确认还要装皮肤，想听原曲就下带音频的曲包。没有键音包也能用，点「关闭击打音效」即可。

## 放在哪

第一次打开，点「设置资源目录…」，选一个文件夹，比如 `simai-song-packs`。已有曲库的话，选 **`Songs` 的上一级**。程序会自动建好这些目录。

| 资源 | 放置位置 | 怎么检查 |
|---|---|---|
| 单曲包 | `Songs/曲名.adx` 或 `Songs/曲名.zip` | 每个包只放一首歌，里面有一份 `maidata.txt` |
| 已解压的谱面 | `Songs/曲名/maidata.txt` | 原曲 `track.mp3` 和曲绘 `bg.jpg` 跟谱面放在一起 |
| 默认皮肤 | `Skins/skin/` | 能找到 `Skins/skin/TapSkins/tap.png` |
| 默认音效 | `sounds/sfx/` | 能找到 `sounds/sfx/tap_perfect.wav` |
| 导出视频 | `Exports/` | 可在「曲库与资源」里改默认导出目录 |

加歌后点「曲库与资源 → 刷新曲库」，在菜单里选歌即可。没刷出来就看看「未识别」里有没有这个包。临时导入的文件不会复制进曲库。

## 去哪找谱

- [iNote 谱面资源](https://adxdls.saop.cc/)可以按曲名或 ID 搜单曲 ADX。例如 [PANDORA PARADOXXX](https://adxdls.saop.cc/charts/834)、[系ぎて](https://adxdls.saop.cc/charts/11663)、[Latent Kingdom](https://adxdls.saop.cc/charts/11612)、[raputa](https://adxdls.saop.cc/charts/11662)。同一首歌有的包只有紫谱（MASTER），想看白谱（Re:MASTER）要确认包里带这个难度。
- 自制谱可以去 [Majdata.net](https://majdata.net/) 或[自制谱仓库](https://github.com/SulfurYang/maimai-Fanmade-Charts)找。
- 想先试试导入，可以下载 [And Revive The Melody 的 maidata.txt](https://raw.githubusercontent.com/chika3742/majdata-charts/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody/maidata.txt)。源码里也有一份，路径是 `examples/And-Revive/maidata.txt`，不带原曲。[谱师的其他作品](https://github.com/chika3742/majdata-charts#ダウンロード方法--how-to-download)

这里的 ADX 指 AstroDX 的 ZIP 格式单曲包。同名的音频文件和多曲合集无法直接导入。谱面、音频和曲绘的使用范围见[资源来源与许可](https://adxdls.saop.cc/license)。

## 安装 KuruMai 皮肤和音效

[下载 KuruMai ZIP](https://github.com/owenliu0924/KuruMai/archive/775bf9dd296c808e906a70842bce6fcc308a4106.zip) · [对应版本](https://github.com/owenliu0924/KuruMai/tree/775bf9dd296c808e906a70842bce6fcc308a4106) · [素材使用说明](https://github.com/owenliu0924/KuruMai/blob/775bf9dd296c808e906a70842bce6fcc308a4106/docs/CREDITS.md)

这套皮肤和音效仅供个人本地使用。请勿再分发或用于公开发布的视频。

解压后打开 `public`，复制下面两个文件夹里的**内容**。不用运行 KuruMai。

| 从这里复制 | 放到曲库的这里 |
|---|---|
| `public/skin/` | `Skins/skin/` |
| `public/sfx/` | `sounds/sfx/` |

如果提示缺图，先检查有没有多套一层 `skin/skin/`。同包的 `skin-deluxe` 只包含部分贴图，单独选它会缺图。已有其他皮肤时，可以直接在左侧「谱面皮肤」和「击打音效」里分别选文件夹，保留原来的默认设置。

开头的预备拍用 `sounds/sfx/answer_clock.wav`，也认 `clock.wav`。音量跟「应答拍手」一起调。没有这个文件也能正常播放和导出，只是开头不打拍。

勾选「粉色星星头」后，蓝色星星头会跟着当前皮肤的普通 TAP 取色，原图不变。如果皮肤自带 `StarSkins/star_pink.png` 或 `StarSkins/star_pink_double.png`，对应的单星头或双星头会优先用这张图。

## 已有 MajdataPlay 资源

从 [StreamingAssets](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/StreamingAssets) 里选 `Skins/default` 和 `SFX`，或者把内容复制到曲库的默认目录。使用前请看[上游的素材说明](https://github.com/TeamMajdata/MajdataPlay#license-and-asset-rights)。

- **键音**支持 WAV、FLAC、OGG、MP3、M4A。常用文件名有 `answer`、`tap_perfect`、`tap_ex`、`break_tap`、`break`、`touch`、`touch_hold_riser`、`touch_hanabi`、`slide`、`slide_break_start` 和 `slide_break_slide`。
- **原曲**用 `track` 作文件名，支持 MP3、OGG、FLAC、WAV 和 M4A。**曲绘**可用 `bg.png`、`bg.jpg`、`cover.png` 或 `cover.jpg`。
- **已有谱面确认视频**可以命名为 `chart.mp4` 或 `chart.mov`，放在 `maidata.txt` 旁边。「节奏解析」会用这段视频替换左侧的谱面预览。
