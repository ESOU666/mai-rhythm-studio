# Charts, skins and sounds

[中文](RESOURCES.md) · Mai Rhythm Studio

The source release includes one practice chart. It contains no songs, jackets, game skins or hit samples. The editor can analyze notation without these resources. For circular playback, select a skin. Hit sounds can be turned off.

## Create a library

Choose **设置资源目录…** on the welcome screen or under **曲库与资源**. Create or select a parent folder such as `Documents/simai-song-packs`. The app adds missing directories without replacing files. If Finder asks to replace an existing folder, back up your library first.

| Relative path | Contents |
|---|---|
| `Songs/Example/maidata.txt` | One Simai chart. Put optional music and jacket files beside it. |
| `Songs/Example.adx` or `Songs/Example.zip` | An alternative to the folder, with exactly one maidata.txt |
| `Skins/skin/TapSkins/tap.png` | One file to check inside a complete MajdataPlay skin |
| `sounds/sfx/tap_perfect.wav` | One file to check inside your sample bank |
| `Exports/` | Default destination unless you choose another folder |

Choose **刷新曲库** to refresh, then open a song and select its difficulty. Reopen the chart if you replaced files while it was loaded. Direct imports open a file in place. Move it into Songs yourself to keep it in the library.

## Find charts

- Open `examples/And-Revive/maidata.txt` with **导入谱面** or [download the same chart](https://raw.githubusercontent.com/chika3742/majdata-charts/6e7822ac9722baede5fda9decd0ba6584f147b97/and-revive-the-melody/maidata.txt). [chika3742's collection](https://github.com/chika3742/majdata-charts#ダウンロード方法--how-to-download) provides additional charts. Music is separate.
- Browse author-shared work on [Majdata.net](https://majdata.net/) or [SulfurYang's chart repository](https://github.com/SulfurYang/maimai-Fanmade-Charts).
- Search the community [iNote chart directory](https://adxdls.saop.cc/) by song or ID, for example [PANDORA PARADOXXX](https://adxdls.saop.cc/charts/834) and [系ぎて](https://adxdls.saop.cc/charts/11663). Choose a single-song AstroDX archive. Only ZIP-based .adx files are supported. Difficulty slots depend on the chart provider. [iNote's terms](https://adxdls.saop.cc/license) distinguish the metadata license from rights in the files.

Only use resources you have permission to use. Obtain audio and artwork from authorized sources and check rights separately before sharing a video.

## Tested KuruMai layout

[Repository at 775bf9d](https://github.com/owenliu0924/KuruMai/tree/775bf9dd296c808e906a70842bce6fcc308a4106) · [Asset terms](https://github.com/owenliu0924/KuruMai/blob/775bf9dd296c808e906a70842bce6fcc308a4106/docs/CREDITS.md)

The upstream kit restricts these game-derived images and sounds to personal, local use. Do not publish or redistribute them. They are outside the code license. Choose separately cleared resources for public videos. This is a community kit with no claim of official authenticity.

Where permitted, [download the pinned source ZIP](https://github.com/owenliu0924/KuruMai/archive/775bf9dd296c808e906a70842bce6fcc308a4106.zip), extract it and open its public directory. No Node installation is needed.

1. Copy the **contents** of `public/skin/` into `Skins/skin/`.
2. Copy the **contents** of `public/sfx/` into `sounds/sfx/`.

Avoid nested skin/skin or sfx/sfx folders. The other skin-deluxe directory is incomplete. The project ZIP contains multiple skins. Select the extracted folders separately using **谱面皮肤** and **击打音效** to try them without changing your defaults.

## Other resources

For a custom or licensed skin, see the [MajdataPlay directory layout](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/StreamingAssets) and [upstream terms](https://github.com/TeamMajdata/MajdataPlay#license-and-asset-rights). If you have that resource set, select `Assets/StreamingAssets/Skins/default` and `Assets/StreamingAssets/SFX` separately.

Supported sample stems include answer, tap_perfect, tap_ex, break_tap, break, touch, touch_hold_riser, touch_hanabi, slide, slide_break_start and slide_break_slide. Use WAV, FLAC, OGG, MP3 or M4A. **关闭击打音效** turns off missing hit sounds. Use those same extensions for song audio named track. Use bg or cover with a .jpg or .png extension for the jacket. An optional chart.mp4 or chart.mov replaces the circular view in the rhythm layout.
