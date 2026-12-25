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
| `--batch` | 批量处理指定目录下的 `maidata.txt` |
| `--audio`, `--artwork` | 手动指定原曲和曲绘 |
| `--start`, `--end`, `--duration` | 按原曲时间填起点、终点或时长，可用秒数或分:秒。终点和时长二选一 |
| `--export-speed` | 导出倍速，0.25× 到 4×，保持原曲音高 |
| `--tap-speed`, `--touch-speed` | 拍击和触摸流速，1.00 到 10.00，每档 0.25 |
| `--speed` | 只调底栏滚速 |
| `--hit-volume 0` | 关闭击打音效。有原曲时也可以用 `--mode track` 只保留原曲 |
| `--still 39.458 -o frame.png` | 导出第 39.458 秒的画面 |
| `--settings` | 指定 JSON 标注文件 |
| `--compat` | 用兼容模式解析谱面 |
| `--no-discover` | 只用手动指定的文件 |
| `--help` | 查看全部参数 |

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
