#!/usr/bin/env python3
"""Command-line interface for one chart or a tree of local song folders."""
from argparse import ArgumentParser, SUPPRESS
from pathlib import Path
import json
import math
import os
import re
import sys

from studio import __version__
from studio.produce import encode,export_analysis,resolve,still,report
from studio.simai import fields,levels,read_text,preferred_slot
from studio.package import unpack
from studio.effects import FORMATS


def timestamp(text):
    text=text.strip().replace("：",":").replace(",",".")
    if ":" not in text:
        value=float(text)
    else:
        if not re.fullmatch(r"\d+:[0-5]?\d(?:\.\d+)?",text):
            raise ValueError("请使用 分:秒.毫秒 或秒数")
        minutes,seconds=text.split(":")
        value=int(minutes)*60+float(seconds)
    if not math.isfinite(value):
        raise ValueError("时间必须是有限数值")
    return value


def parser():
    p=ArgumentParser(description="谱面节奏制片 · Simai → MP4")
    p.add_argument("--version",action="version",version="Mai Rhythm Studio v"+__version__)
    p.add_argument("input",type=Path,help="单曲 ADX、ZIP、maidata.txt、歌曲目录，或配合 --batch 的曲库目录")
    p.add_argument("-d","--difficulty",help="槽位 1–7，auto 自动选谱，all 读取全部非空难度。ADX 默认 auto，其余默认 5")
    p.add_argument("-o","--output",type=Path,help="单曲 MP4 路径，或批量模式的新目录")
    p.add_argument("--info",action="store_true",help="只列出分析摘要")
    p.add_argument("--live",action="store_true",help="通过标准输入输出实时预览单谱，不写入成片")
    p.add_argument("--analysis",type=Path,help="保存分析报告、原始起音表和合并后的节奏表到指定目录")
    p.add_argument("--batch",action="store_true",help="依次处理所有子目录中的 maidata.txt")
    p.add_argument("--still",type=float,help="只生成指定片内进度时刻的画面，输出文件为 PNG")
    p.add_argument("--start",type=timestamp,help="原谱起点，支持秒数和 分:秒.毫秒。整曲默认包含片头")
    span=p.add_mutually_exclusive_group()
    span.add_argument("--duration",type=float,help="按原谱秒数计的片段时长，省略则到结尾")
    span.add_argument("--end",type=timestamp,help="原谱终点，不含该时刻。省略起点时从进度条零秒开始")
    p.add_argument("--fps",type=int,choices=[30,60,120],default=120)
    p.add_argument("--height",type=int,choices=[540,720,1080],default=1080)
    p.add_argument("--layout",choices=["rhythm","focus"],default="rhythm",help="节奏解析或谱面近景")
    p.add_argument("--pink-star-heads",action="store_true",help="将蓝色星星头改成普通 TAP 的粉色，保留双押和绝赞的原色")
    p.add_argument("--red-star-heads",dest="pink_star_heads",action="store_true",help=SUPPRESS)
    p.add_argument("--hide",type=lambda s:s.split(","),default=(),
                   help="隐藏画面元素，用逗号分隔 tap,hold,slide,touch,break,guides,effects")
    p.add_argument("--crf",type=int,default=16,help="10–32，越小画质越高")
    p.add_argument("--note-scale",type=float,help="谱面区 Note 大小倍率 0.5–1.65")
    p.add_argument("--lane-scale",type=float,help="节奏条标记大小倍率 0.6–1.4")
    p.add_argument("--tap-speed","--note-speed",type=float,help="左侧拍击流速，1.00–10.00，间隔 0.25")
    p.add_argument("--touch-speed",type=float,help="触摸流速，1.00–10.00，间隔 0.25")
    p.add_argument("--slide-delay",type=float,help="星星流速，-1.0 至 +1.0，每档 0.1，负数提前亮轨，正数推迟")
    p.add_argument("--slide-offset",type=float,help="滑条出现时间偏移，秒，正数推迟")
    # Older desktop builds pass the standard backend explicitly.
    p.add_argument("--motion",choices=["majdata"],help=SUPPRESS)
    p.add_argument("--export-speed",type=float,default=1.,help="导出倍速 0.25–4.0，保持音高，画面与击打同步变速")
    p.add_argument("--keep-note-speed",action="store_true",help="变速时保持拍击和触摸流速，默认跟随倍速")
    p.add_argument("--speed",type=float,help="节奏条滚动速度倍率 0.2–4.0")
    p.add_argument("--audio",type=Path,help="指定本地音轨")
    p.add_argument("--sounds",type=Path,help="音效目录或 ZIP，资源库默认使用 sounds/sfx")
    p.add_argument("--skin",type=Path,help="谱面皮肤目录或 ZIP，资源库默认使用 Skins/skin")
    p.add_argument("--hit-volume",type=float,default=1.,help="击打音效总音量倍率 0–2")
    p.add_argument("--answer-volume",type=float,help="应答拍手音量倍率 0–2，0 只保留分类音效")
    p.add_argument("--count-in",choices=["auto","before","off"],default="auto",help="预备拍位置，自动、曲前或关闭")
    p.add_argument("--clock-count",type=int,help="指定预备拍数（0–64），默认跟谱")
    p.add_argument("--artwork",type=Path,help="指定本地封面")
    p.add_argument("--preview",type=Path,help="用已有的谱面确认视频替换左侧的谱面预览")
    p.add_argument("--skip",type=float,default=0.,help="左侧视频的片头秒数，相对歌曲音轨零秒")
    p.add_argument("--mode",choices=["auto","study","answer","track","mix"],default="auto",
                   help="自动、合成练习伴奏、纯击打声、纯音乐或音乐叠击打声")
    p.add_argument("--shift",type=float,default=0.,help="整体偏移修正（秒），正数延后谱面")
    p.add_argument("--settings",type=Path,help="手工标注 JSON，默认读取同目录 marks_难度.json 或 marks.json")
    p.add_argument("--no-profile",action="store_true",help=SUPPRESS)
    p.add_argument("--no-discover",action="store_true",help="只使用显式传入的素材")
    p.add_argument("--compat",action="store_true",help="兼容处理少数不规范写法，并显示警告")
    return p


def progress(n,total):
    print(f"\r编码 {100*n/total:5.1f}%  {n}/{total}",end="",flush=True)


def run(a):
    if a.live and (a.batch or a.difficulty=="all" or a.info or a.output or a.analysis or a.still is not None):
        raise ValueError("实时预览只适用于单个工程，不接受文件输出参数")
    if not a.no_discover and (a.skin is None or a.sounds is None):
        # Resolve defaults before unpacking an archive into temporary storage.
        path=a.input.resolve()
        if path.name.lower()=="maidata.txt":
            path=path.parent
        folder=path if a.batch else path.parent
        root=folder.parent if folder.name=="Songs" else folder
        if (root/"Songs").is_dir():
            def installed(folders,markers):
                for candidate in folders:
                    directory=root/candidate
                    if any((directory/name).is_file() and os.access(directory/name,os.R_OK)
                           for name in markers):
                        return directory
            if a.skin is None:
                a.skin=installed(("Skins/skin","Skins/KuruMai/public/skin","Skins/default"),
                                 ("TapSkins/tap.png",))
            if a.sounds is None:
                a.sounds=installed(("sounds/sfx","Skins/KuruMai/public/sfx"),
                                   tuple("tap_perfect"+suffix for suffix in FORMATS))
    if a.batch:
        library=a.input/"Songs"
        return run_files(a,library if library.is_dir() else a.input)
    if a.live and os.environ.get("MAI_PREVIEW_SOURCE"):
        # The audio process owns the unpacked ADX until the editor closes it.
        return run_files(a,Path(os.environ["MAI_PREVIEW_SOURCE"]),
                         preview_track_seconds=float(os.environ["MAI_PREVIEW_SECONDS"]))
    with unpack(a.input) as src:
        return run_files(a,src)


def run_files(a,src,*,preview_track_seconds=None):
    tasks=[]
    multi=a.batch or a.difficulty=="all"
    if a.batch:
        if not a.input.is_dir():
            raise ValueError("--batch 需要曲库目录")
        if a.audio or a.artwork or a.preview or a.settings:
            raise ValueError("批量模式请把每首歌的素材放在对应的子目录中")
        files=sorted(src.rglob("maidata.txt"))
    else:
        files=[src/"maidata.txt" if src.is_dir() else src]
    for source in files:
        requested=a.difficulty or ("auto" if a.input.suffix.lower()==".adx" and not a.batch else "5")
        if requested in ("auto","all"):
            data=fields(read_text(source))
            slots=levels(data) if requested=="all" else [preferred_slot(data)]
        else:
            slots=[int(requested)]
        tasks.extend((source,d) for d in slots)
    if not tasks:
        raise ValueError("没有找到可用的谱面和难度")
    if multi and a.output and a.output.suffix.lower() in (".mp4",".png",".jpg"):
        raise ValueError("多曲输出需要一个目录")
    errors=[]
    summaries=[]
    for idx,(file,slot) in enumerate(tasks,1):
        sub=(file.parent.relative_to(src) if a.batch else Path("."))/f"slot-{slot}"
        try:
            p=resolve(file,slot,settings=a.settings,shift=a.shift,strict=not a.compat,discover=not a.no_discover,
                      audio=a.audio,artwork=a.artwork,preview=a.preview,skip=a.skip,mode=a.mode,
                      scales={"note_scale":a.note_scale,"lane_scale":a.lane_scale,"speed":a.speed,
                              "answer_volume":a.answer_volume,"tap_speed":a.tap_speed,
                              "touch_speed":a.touch_speed,"slide_delay":a.slide_delay,"slide_offset":a.slide_offset},
                      sounds=a.sounds,hit_volume=a.hit_volume,skin=a.skin,layout=a.layout,export_speed=a.export_speed,
                      keep_note_speed=a.keep_note_speed,preview_track_seconds=preview_track_seconds,hide=a.hide,
                      count_in=a.count_in,clock_count=a.clock_count,pink_star_heads=a.pink_star_heads)
            if a.live:
                from studio.live import serve
                if preview_track_seconds is not None:
                    if p.tl.digest!=os.environ.get("MAI_PREVIEW_DIGEST"):
                        raise ValueError("预览期间谱面已变更，请重新载入")
                    # Extra renderers reuse the audio owner's decision without
                    # decoding its sound bank or opening its music a second time.
                    if os.environ.get("MAI_PREVIEW_CLOCK")=="1":
                        p.tl.enable_clock(a.count_in)
                return serve(p,sys.stdin,sys.stdout.buffer)
            start,duration=a.start,a.duration
            if a.end is not None:
                start=0. if start is None else start
                limit=p.tl.end-p.tl.origin
                if start<0 or a.end>limit+.000501:
                    raise ValueError(f"片段需位于原谱进度条内，范围为 0 至 {limit:.3f} 秒")
                duration=min(a.end,limit)-start
                if duration<.01-1e-9:
                    raise ValueError("终点需比起点晚至少 0.01 秒")
            if a.info:
                # CLI callers decode this as a single JSON document.
                # Compatibility warnings are already in the report.
                summaries.append(report(p))
            else:
                print(f"[{idx}/{len(tasks)}] {p.tl.info['title']}  {slot}  "
                      f"{p.tl.chart.count()['total']} notes  {p.tl.total} 段  {p.voice()}")
                for w in p.tl.chart.warnings:
                    print("兼容提示",w,file=sys.stderr)
            if a.analysis:
                export_analysis(p,a.analysis/sub if multi else a.analysis)
            if a.info or (a.analysis and not a.output and a.still is None):
                continue
            filename="preview.png" if a.still is not None else "rhythm.mp4"
            dest=(a.output or Path("renders"))/sub/filename if multi else (a.output or Path(filename))
            if a.still is not None:
                still(p,a.still,dest,a.height)
            else:
                result=encode(p,dest,a.fps,a.height,start,duration,a.crf,progress)
                print(f"\n解码检查通过，{result['frames']} 帧")
            print(dest.resolve())
        except (ValueError,TypeError,KeyError,RuntimeError,OSError,IndexError) as e:
            errors.append(str(e))
            print(f"{file} · {slot} 失败，{e}",file=sys.stderr)
    if errors:
        raise ValueError(f"{len(tasks)} 个任务中有 {len(errors)} 个未完成")
    if a.info:
        print(json.dumps(summaries if multi else summaries[0],ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        run(parser().parse_args())
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit("本次生成已取消")
