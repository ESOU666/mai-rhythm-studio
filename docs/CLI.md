# 命令行与手工标注 · CLI

[中文首页](../README.md) · [English](../README.en.md) · [下载与放置说明](../RESOURCES.md)

从仓库根目录执行。纯文本分析只需 Python 依赖，原生库用于圆盘渲染和保留音高的音频变速。Run commands at the root. Install Python dependencies for analysis. Build the native libraries before rendering.

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python make.py examples/And-Revive -d 5 --info
.venv/bin/python make.py examples/And-Revive -d all --info
.venv/bin/python make.py examples/And-Revive -d 5 --analysis analysis
```

单谱输出一个 JSON 对象，多任务时输出数组。`warnings` 含兼容模式提示，`missing_skin_slots` 和 `missing_sound_slots` 列出当前谱缺少的资源。查看报告目录中的 `analysis.json`、`events.csv`、`raw.csv` 和 `sounds.csv`。单纯分析不要求媒体文件。

Single-chart queries return a JSON object. Multi-job queries return an array. The fields above contain parser warnings and missing resources. The analysis directory contains a summary, rhythm events, raw onsets and the sample schedule.

## 片段示例 · Render an excerpt

以下示例假定已按说明在文稿目录放置资源，使用自己的路径替换。为输出选择新的文件名。Replace the library path with yours, supply your own resources and use new output paths.

```sh
library="$HOME/Documents/simai-song-packs"
.venv/bin/python make.py examples/And-Revive -d 5 \
  --skin "$library/Skins/skin" --sounds "$library/sounds/sfx" \
  --start 0:35 --end 0:43 --export-speed 0.75 --height 1080 --fps 60 -o example.mp4
```

| 参数 | 用法 |
|---|---|
| `-d auto`, `-d 5`, `-d 6`, `-d all` | Automatic, Master, Re:Master, all nonempty slots |
| `--layout rhythm`, `--layout focus` | Rhythm analysis or enlarged playfield |
| `--batch` | Find each maidata.txt beneath the input folder |
| `--audio`, `--artwork` | Override the song or cover file |
| `--start`, `--end`, `--duration` | Chart time, in seconds or minutes:seconds. Use either end or duration |
| `--export-speed` | 0.25–4.0, pitch-preserving music |
| `--tap-speed`, `--touch-speed` | 1.00–10.00, step 0.25 |
| `--speed` | Rhythm strip scroll rate only |
| `--hit-volume 0` | Disable hit samples. Use `--mode track` for music only when available |
| `--still 39.458 -o frame.png` | Render one still without audio |
| `--settings`, `--compat` | Custom JSON marks, tolerant notation parser |
| `--no-discover` | Use explicit input files only |
| `--help` | All options in Chinese |

在歌曲目录添加 `marks_5.json` 只作用于 Master，多个难度共用 `marks.json`。A difficulty-specific file takes precedence over marks.json. Remove the file to restore default behavior.

### 扫键、伪双押与拍号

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
