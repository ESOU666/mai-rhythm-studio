# 命令行与手工标注

[项目首页](../README.md) · [谱面、皮肤和音效](../RESOURCES.md)

以下命令都在项目根目录运行。只看物量、导出节奏点和键音时间表，装好 Python 依赖就够了。要预览谱面或变速导出，先按[源码构建说明](../README.md#从源码构建)编译应用。

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python make.py examples/And-Revive -d 5 --info
.venv/bin/python make.py examples/And-Revive -d all --info
.venv/bin/python make.py examples/And-Revive -d 5 --analysis analysis
```

`--info` 输出 JSON，单张谱是一个对象，多张谱是数组。`warnings` 记录兼容模式下的提示，`missing_skin_slots` 和 `missing_sound_slots` 分别列出缺少的贴图和键音。

`score_details` 中的 `tap_great`、`break_50`、`break_100` 是扣掉的达成率百分点。`sss_plus` 是 SSS+ 容错折合的 TAP GREAT 数，`whole_greats` 是整粉上限。没有 BREAK 的自制谱只列 TAP GREAT 扣分，其余值为 `null`。

`--analysis analysis` 会把结果写进 `analysis/`。看物量用 `analysis.json`，查分音和等效 BPM 用 `events.csv`，核对原谱和键音时间用 `raw.csv` 和 `sounds.csv`。

## 导出片段

下面的命令把示例紫谱的 0:35 到 0:43 放慢到 0.75 倍。将 `library` 改成自己的曲库路径。输出文件重名时，换个文件名再运行。

```sh
library="$HOME/Documents/simai-song-packs"
.venv/bin/python make.py examples/And-Revive -d 5 \
  --skin "$library/Skins/skin" --sounds "$library/sounds/sfx" \
  --start 0:35 --end 0:43 --export-speed 0.75 --height 1080 --fps 60 -o example.mp4
```

| 参数 | 用法 |
|---|---|
| `-d auto`, `-d 5`, `-d 6`, `-d all` | 自动选难度、紫谱、白谱、全部已有难度 |
| `--layout rhythm`, `--layout focus` | 节奏解析、谱面近景 |
| `--pink-star-heads` | 把蓝色星星头换成普通 TAP 的粉色。双押、绝赞和沿轨道移动的星星保留原色 |
| `--hide tap,hold,touch,break` | 只看滑条和移动星星。可隐藏 `tap`、`hold`、`slide`、`touch`、`break`、`guides`（引导线）、`effects`（击打特效），用英文逗号分隔。保留全谱键音与统计 |
| `--batch` | 批量处理指定目录下的 `maidata.txt` |
| `--audio`, `--artwork` | 手动指定原曲和曲绘 |
| `--start`, `--end`, `--duration` | 按原曲时间填起点、终点或时长，可用秒数或分:秒。终点和时长二选一 |
| `--export-speed` | 导出倍速，0.25× 到 4×，保持原曲音高 |
| `--keep-note-speed` | 变速时保持拍击和触摸流速。省略时音符跟着歌曲一起变速 |
| `--tap-speed`, `--touch-speed` | 拍击和触摸流速，1.00 到 10.00，每档 0.25 |
| `--slide-delay` | 星星流速，−1.0 到 +1.0，每档 0.1，默认 +0。负数提前亮轨，正数推迟亮轨 |
| `--slide-offset` | 在星星流速的基础上按秒微调亮轨时机，范围 −0.5 到 +0.5 秒，正数推迟 |
| `--speed` | 只调底栏滚速 |
| `--hit-volume 0` | 关闭击打音效。有原曲时也可以用 `--mode track` 只保留原曲 |
| `--count-in` | `auto` 尽量在前奏里打拍，`before` 固定在曲前，`off` 关闭预备拍 |
| `--clock-count` | 手动指定预备拍数，0 到 64，默认跟谱 |
| `--still 39.458 -o frame.png` | 导出第 39.458 秒的画面 |
| `--settings` | 指定 JSON 标注文件 |
| `--compat` | 用兼容模式解析谱面 |
| `--no-discover` | 只用手动指定的文件 |
| `--help` | 查看全部参数 |

例如加上 `--export-speed 0.75 --keep-note-speed --slide-delay -0.3`，歌曲放慢到 0.75 倍，拍击和触摸保持设定流速，SLIDE 提早三档亮轨。起滑、收尾和键音仍跟着歌曲走。单曲标注也可设置 `slide_delay` 和 `slide_offset`。外部确认视频里的音符已经录好，只能跟随视频倍速。

## 开头的预备拍

谱面没写初始分音时，默认按 `{4}` 读。例如 `(193),,,,{12}E2` 先空四拍，到 `E2` 才切换到十二分音符。空拍是谱面的一部分，关闭预备拍也会保留。

拍数优先用 `--clock-count`，其次是标注里的 `clock_count`，再读谱面的 `&clock_count`。写 0 就不响。都没写时，若首段从第 0 拍开始，取 `meter` 标出的首小节整数拍数，否则用 4。像 `{16}` 这样的分音指令不影响拍数。

拍速取第一颗音符所在位置的 BPM。例如 120 BPM 的三拍相隔 0.5 秒。第一颗音符在 1.5 秒或之后，就从原曲 0 秒开始打拍。更早出键时，预备拍提前到曲前，原曲和谱面仍然对齐。变速会一起改变拍速。指定 `--start` 或 `--end` 截取片段时不打预备拍。

## 扫键、伪双押与拍号

在单曲目录里放 `marks_5.json` 只改紫谱，`marks_6.json` 只改白谱。各难度共用的标注写在 `marks.json` 里。同一难度有专用文件时优先读专用文件。移走标注文件即可恢复默认显示。

先用 `--analysis` 输出 `raw.csv` 查看起音编号。相同时刻只占一个编号。再写入标注文件，例如下面这组参数可用于一个至少有 40 个起音和 8 小节的谱面。

```json
{
  "merge": [[14, 15]],
  "sweeps": [[21, 24]],
  "regular": [[31, 36]],
  "meter": {"4-5": 7, "8": 3},
  "metadata": {"genre": "Original", "id": "Study 1"},
  "note_scale": 1,
  "lane_scale": 1
}
```

- 所有手工范围都从 1 开始，包含首尾。使用标注前的原始 ID。自动标记基于相邻键位、方向、间隔和时间密度。
- `merge` 将范围合到首个时刻，适合已确认的伪双押。用 `split` 中的单个 ID 禁止自动合并。原始计分音符数和轨迹不受影响。
- `sweeps` 将范围头保留为大点，后续点缩小并隐藏重复数字。`regular` 恢复普通点。`auto_merge` 和 `auto_sweep` 可以分别设为 false。
- `meter` 的值为四分音符拍数。默认 4 拍，支持 3、7、8 拍和分数拍。`grids` 可以指定某个小节显示的格数。
- `start_beat` 指定第 1 段从第几拍开始，不会裁掉原曲前奏。`intro` 指整曲导出时从第 1 段往前预留的秒数，已包含原曲前奏。片尾 `outro` 也按秒配置。仅当需要手动控制时才设置这些值。`segments` 指定总段数，不能截掉起音。
- `approach` 为圆键出现到命中的时长，`flight` 为其中向外运动的时长，其余时间用于内圈长大。均为秒。`color_scale` 仅改变分音配色。
- `events.csv` 区分音轨时间、进度条时间和成片时间。常速下，后两者相差进度零点之前的额外片头时长。`analysis.json` 用 `origin_in_track` 和 `segment_origin_in_track` 分别记录进度零点与第 1 段的原曲时刻。标注文件可以随时移走，原谱无需改动。
