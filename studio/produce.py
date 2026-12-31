"""Local file adapters, analysis exports and streaming H.264/AAC encoding."""
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import dataclass
from functools import lru_cache
import csv
import hashlib
import json
import math
import os
import subprocess
import imageio_ffmpeg
from PIL import Image

from .simai import parse,read_text
from .timing import Timeline, note_value
from .video import DISC_ZOOM, Film, inset_bounds
from .focus import FocusFilm
from .audio import write_audio
from .tempo import validate_speed, music_file
from .effects import CLOCK_KEYS, library, schedule, GAINS, SR, bundled
from .majdata import ENGINE, REVISION
from .wardrobe import discover_skin, missing
from .notes import category, hidden_mask, score_details
from collections import Counter


@lru_cache(maxsize=24)
def track_length(path,mtime,size):
    """Decoded sample count, including quiet song tails but excluding MP3 delay/padding."""
    args=[imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin","-xerror",
          "-protocol_whitelist","file,pipe","-i",str(path),"-map","0:a:0","-ar","48000",
          "-ac","1","-f","s16le","pipe:1"]
    total=0
    with subprocess.Popen(args,stdout=subprocess.PIPE) as p:
        for block in iter(lambda: p.stdout.read(256*1024),b""):
            total+=len(block)
        if p.wait() or not total:
            raise ValueError(f"无法解码音轨 {path.name}")
    return total/96000


@dataclass
class Project:
    path: Path
    tl: Timeline
    audio: Path = None
    artwork: Path = None
    preview: Path = None
    skip: float = 0.
    mode: str = "auto"
    track_seconds: float = 0.
    samples: dict = None
    hit_volume: float = 1.
    layout: str = "rhythm"
    export_speed: float = 1.
    keep_note_speed: bool = False
    hidden: int = 0
    pink_star_heads: bool = False

    @property
    def note_rate(self):
        return self.export_speed if self.keep_note_speed else 1.

    def film(self,height,*,note_rate=None,factory=None):
        factory=factory or (FocusFilm if self.layout=="focus" else Film)
        rate=self.note_rate if note_rate is None else note_rate
        film=factory(self.tl,height,self.artwork,self.preview is not None,note_rate=rate)
        if self.hidden:film.stage.hidden=self.hidden
        if self.pink_star_heads:film.stage.pink_star_heads=True
        return film

    def voice(self):
        if self.mode=="auto":
            return "mix" if self.audio else "study"
        if self.mode in ("track","mix") and not self.audio:
            raise ValueError("配乐模式需要选择音轨")
        return self.mode


def resolve(source,difficulty=5,settings=None,shift=0.,strict=True,discover=True,
            audio=None,artwork=None,preview=None,skip=0.,mode="auto",scales=None,sounds=None,hit_volume=1.,skin=None,
            layout="rhythm",export_speed=1.,keep_note_speed=False,preview_track_seconds=None,hide=(),
            count_in="auto",clock_count=None,pink_star_heads=False):
    export_speed=validate_speed(export_speed)
    if count_in not in ("auto","before","off"):
        raise ValueError("预备拍可选 auto、before 或 off")
    target=Path(source).expanduser().resolve()
    if target.is_dir():
        target=target/"maidata.txt"
    if not target.is_file():
        raise ValueError(f"找不到输入谱面 {target}")
    def choose(explicit,names):
        if explicit:
            file=Path(explicit).expanduser().resolve()
            if not file.is_file():
                raise ValueError(f"找不到输入文件 {file}")
            return file
        if discover and target.name.lower()=="maidata.txt":
            for name in names:
                file=target.with_name(name)
                if file.is_file():
                    return file
    if settings is None and discover and target.name.lower()=="maidata.txt":
        for name in (f"marks_{difficulty}.json","marks.json"):
            if target.with_name(name).is_file():
                settings=target.with_name(name)
                break
    if settings and not isinstance(settings,dict):
        settings=json.loads(Path(settings).read_text(encoding="utf-8-sig"))
    if not isinstance(settings,(dict,type(None))):
        raise ValueError("标注必须是一个 JSON 对象")
    settings={**(settings or {}),**{k:v for k,v in (scales or {}).items() if v is not None}}
    if clock_count is not None:
        settings["clock_count"]=clock_count
    chart=parse(read_text(target),difficulty,shift,strict)
    tl=Timeline(chart,settings)
    tl.skin=discover_skin(target,skin,discover)
    project=Project(target,tl,choose(audio,["track.mp3","track.ogg","track.wav","track.flac","track.m4a"]),
                   choose(artwork,["bg.png","bg.jpg","cover.png","cover.jpg"]),
                   choose(preview,["chart.mp4","chart.mov"]),float(skip),mode)
    project.hit_volume=float(hit_volume)
    if layout not in ("rhythm","focus"):
        raise ValueError("画面可选 rhythm 或 focus")
    project.layout=layout
    project.export_speed=export_speed
    project.keep_note_speed=keep_note_speed
    project.hidden=hidden_mask(hide)
    project.pink_star_heads=pink_star_heads
    if project.preview and pink_star_heads:
        raise ValueError("外部确认视频无法修改星星头颜色，请使用内置谱面预览。")
    if project.preview and project.hidden:
        raise ValueError("外部确认视频无法过滤谱面元素，请使用内置谱面预览。")
    if project.preview and layout=="focus":
        raise ValueError("「谱面近景」不支持外部谱面确认视频，请切换到「节奏解析」。")
    if project.preview and (keep_note_speed or tl.slide_delay):
        raise ValueError("外部视频中的谱面流速和星星流速无法调整，请使用内置谱面预览。")
    if not 0<=project.hit_volume<=2:
        raise ValueError("击打音量范围 0 至 2")
    project.samples={}
    # Only the audio owner opens the sample bank and measures the music.
    # A sibling drawing frames must use exactly the same decoded end time.
    if preview_track_seconds is not None:
        if not math.isfinite(preview_track_seconds) or preview_track_seconds<0:
            raise ValueError("预览音轨长度无效")
        project.track_seconds=preview_track_seconds
        if project.track_seconds:
            tl.include_track(project.track_seconds)
        return project
    if sounds:
        project.samples=library(Path(sounds).expanduser())
        if not project.samples:
            raise ValueError("音效目录没有识别到 answer.wav、tap.wav 或其他支持的音效")
    elif discover and target.name.lower()=="maidata.txt":
        for folder in [target.parent/"sounds",target.parent.parent/"sounds"]:
            if folder.is_dir():
                project.samples=library(folder)
                if project.samples:break
    if not project.samples and tl.skin and tl.skin.sounds:
        project.samples=tl.skin.sounds
    if project.voice() in ("mix","track"):
        stat=project.audio.stat()
        project.track_seconds=track_length(project.audio,stat.st_mtime_ns,stat.st_size)
        tl.include_track(project.track_seconds)
    # A missing optional sample or muted answer layer must not insert silence.
    if (project.voice()!="track" and project.hit_volume and tl.answer_volume
            and any(key in project.samples for key in CLOCK_KEYS)):
        tl.enable_clock(count_in)
    return project


def report(project,*,preview=False,cues=None):
    tl=project.tl
    c=tl.chart
    # Reporting the cue schedule must work before any media is installed.
    # Keep aliases resolved by schedule() and inspect only the bank in use.
    if cues is None:
        cues=schedule(tl,project.samples) if project.voice()!="track" else []
    fallback=bundled() if any(not cue.local for cue in cues) else {}
    samples={**fallback,**(project.samples or {})}
    absent={cue.key for cue in cues if cue.gain and project.hit_volume and cue.key not in samples}
    summary={
        "title":tl.info["title"],"slot":c.difficulty,"chart_sha256":tl.digest,
        "metadata":tl.info,"counts":c.count(),"segments":tl.total,
        "renderer":"external" if project.preview else ENGINE,
        "skin":tl.skin.name if tl.skin else "",
        "missing_skin_slots":[] if project.preview else missing(tl),
        "skin_overrides":tl.skin.hashes if tl.skin else {},
        "tap_speed":tl.tap_speed,"touch_speed":tl.touch_speed,"lane_speed":tl.speed/960,
        "slide_offset":tl.slide_offset,"slide_delay":tl.slide_delay,
        "pink_star_heads":project.pink_star_heads,
        "progress_seconds":tl.end-tl.origin,
        "clock_count":tl.clock_count,"clock_source":tl.clock_source,"clock_bpm":tl.clock_bpm,
        "clock_times":list(tl.clock_times),"pre_roll_seconds":tl.pre_roll,
        "film_seconds":(tl.film_end-tl.film_start)/project.export_speed,
        "warnings":c.warnings,"mix":project.voice(),"track_seconds":project.track_seconds,
        "samples":{name:path.name for name,path in (project.samples or {}).items()},
        "missing_sound_slots":sorted(absent),
    }
    summary["score_details"]=score_details(summary["counts"])
    if preview:
        # Private IPC only. Never save an unpacked path in exported metadata.
        # Integer milliseconds are sufficient for predicting drawing load.
        # The renderer and audio clock still use the original chart times.
        heads=[]
        kinds=[]
        for event in c.events:
            for hit in event.hits:
                if not hit.touch:
                    heads.append(round((event.time-tl.origin)*1000))
                    kinds.append(category(hit))
        return {**summary,"preview_source":str(project.path),"preview_heads":heads,"preview_kinds":kinds,
                "approach_seconds":tl.approach}
    groups=[]
    for i,p in enumerate(tl.points):
        if p.small:
            if i and not tl.points[i-1].small:
                groups.append([tl.points[i-1].ids[0],p.ids[-1]])
            else:
                groups[-1][-1]=p.ids[-1]
    return {
        **summary,"raw_onsets":len(c.events),"rhythm_points":len(tl.points),
        "merges":[p.ids for p in tl.points if len(p.ids)>1],"sweeps":groups,
        "segment_grids":tl.grid,"origin_in_track":tl.origin,
        "segment_origin_in_track":tl.segment_origin,
        "renderer_revision":None if project.preview else REVISION,"motion":tl.motion,
        "layout":project.layout,
        "note_scale":tl.note_scale,"lane_scale":tl.lane_scale,
        "flight_seconds":tl.flight,"approach_seconds":tl.approach,"touch_seconds":tl.touch_time,
        "slide_lead_seconds":tl.slide_lead,
        "keep_note_speed":project.keep_note_speed,
        "playback_approach_seconds":tl.approach*project.note_rate/project.export_speed,
        "playback_touch_seconds":tl.touch_time*project.note_rate/project.export_speed,
        "guide_times":tl.guides,"hidden_rhythm_points":[p.ids for p in tl.points if p.hidden],
        "intro_seconds":tl.intro/project.export_speed,
        "export_speed":project.export_speed,
        "last_sound":c.last_sound,
        "tempos":[dict(seconds=round(t-tl.origin,8),beat=round(b,8),bpm=bpm) for t,b,bpm in c.tempos],
        "source_tempos":[dict(seconds=round(t-tl.origin,8),beat=round(b,8),bpm=bpm)
                         for t,b,bpm in tl.source_chart.tempos],
        "hit_volume":project.hit_volume,"mix_gain":MIX_GAIN if project.voice()=="mix" else 1.,
        "hit_model":("local + MajdataPlay SFX" if project.samples and fallback else
                     "local" if project.samples else "MajdataPlay SFX" if fallback else ""),
        "sound_sha256":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in samples.items()
                        if k in GAINS or (tl.clock_times and k in CLOCK_KEYS)},
        "answer_volume":tl.answer_volume,"bundled_slots":sorted(set(GAINS).intersection(fallback)),
        "cue_counts":dict(Counter(c.key for c in cues)),
        "audio_tracks":["mix","track"] if project.voice()=="mix" else [project.voice()],
        "inputs":{key:{"name":src.name,"sha256":hashlib.sha256(src.read_bytes()).hexdigest()}
                  for key,src in (("simai",project.path),("audio",project.audio),("artwork",project.artwork))
                  if src and (key!="audio" or project.voice() in ("mix","track"))},
    }


def new_path(target):
    target=Path(target).expanduser().resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        raise FileExistsError(f"输出已存在，请另取文件名 {target}")
    return target


def export_analysis(project,directory):
    tl=project.tl
    root=Path(directory)
    reportfile=new_path(root/"analysis.json")
    events=new_path(root/"events.csv")
    raw=new_path(root/"raw.csv")
    cuefile=new_path(root/"sounds.csv")
    with cuefile.open("x",encoding="utf-8-sig",newline="") as stream:
        w=csv.writer(stream)
        w.writerow(["track_sample","film_sample","slot","file","local","gain","gate_end_track_sample"])
        if project.voice()!="track":
            for c in schedule(tl,project.samples):
                sample=project.samples[c.key] if c.local else bundled().get(c.key)
                filename=sample.name if sample else ""
                w.writerow([c.at,round((c.at-round(tl.film_start*SR))/project.export_speed),c.key,filename,int(c.local),
                            round(project.hit_volume*c.gain,6),c.until])
    reportfile.write_text(json.dumps(report(project),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    with raw.open("x",encoding="utf-8-sig",newline="") as stream:
        w=csv.writer(stream)
        w.writerow(["raw_id","track_second","analysis_second","beat","pads","pseudo"])
        for e in tl.source_chart.events:
            w.writerow([e.id,round(e.time,8),round(e.time-tl.origin,8),round(e.beat,8),
                        "/".join(h.pad for h in e.hits),int(e.pseudo)])
    with events.open("x",encoding="utf-8-sig",newline="") as stream:
        w=csv.writer(stream)
        w.writerow(["raw_ids","track_second","analysis_second","film_second","beat","segment",
                    "pads","sweep_dot","label","equiv_16_bpm","color_key","visible"])
        for p in tl.points:
            w.writerow(["+".join(map(str,p.ids)),round(p.time,8),round(p.time-tl.origin,8),
                        round((p.time-tl.film_start)/project.export_speed,8),round(p.beat,8),p.bar,
                        "/".join(h.pad for h in p.hits),int(p.small),
                        "" if p.small or p.hide_label or p.hidden else note_value(p.unit)[0],
                        round(tl.current(p.time)[1],4),p.ink,int(not p.hidden)])


# Preserve AAC inter-sample headroom on simultaneous breaks without pumping
# the music at every accent. Apply the same trim to both stems.
MIX_GAIN=.78
MIX_LIMIT="alimiter=limit=0.685:attack=3:release=24:level=false:latency=true"


def command(project,work,frame_size,start,seconds,fps,crf,output,active_seconds=None,*,include_clock=True):
    tl=project.tl
    ff=[imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin"]
    if frame_size:
        w,h=frame_size
        if not project.preview:
            # The main film only needs RGBA -> YUV conversion. Limit filter
            # scheduling overhead independently of x264's encoding threads.
            ff.extend(["-filter_complex_threads","2"])
        ff.extend(["-f","rawvideo","-pix_fmt","rgba","-s",f"{w}x{h}","-r",str(fps),"-i","pipe:0"])
    filters=[]
    index=int(bool(frame_size))
    mode=project.voice()
    rate=project.export_speed
    # The final partial video frame is rounded up. Do not let a note on the
    # exclusive end boundary bleed into that extra fraction of a frame.
    trim="" if active_seconds is None else f",atrim=end_sample={round(active_seconds*SR)}"

    def input_file(src,offset):
        nonlocal index
        if offset>0:
            ff.extend(["-ss",f"{offset:.9f}"])
        ff.extend(["-protocol_whitelist","file,pipe","-i",str(src)])
        index+=1
        return index-1

    if mode in ("mix","track"):
        if rate==1.:
            track=input_file(project.audio,start)
            delay=round(max(0.,-start)*SR)
            guard=""
        else:
            stretched=music_file(project,work,start,seconds)
            ff.extend(["-f","f32le","-ar",str(SR),"-ac","2"])
            track=input_file(stretched,0.)
            delay=0
            guard=",alimiter=limit=0.73:attack=3:release=24:level=false:latency=true"
        split=",asplit=2[clean][music]" if mode=="mix" else "[music]"
        filters.append(f"[{track}:a:0]aresample=48000,asetpts=PTS-STARTPTS,adelay={delay}S:all=1,volume={.71*MIX_GAIN}{guard}{trim},apad"+split)
    if mode!="track":
        voice=work/"sound.wav"
        cues=schedule(tl,project.samples,include_clock=False) if tl.clock_times and not include_clock else None
        write_audio(voice,tl,start,seconds,mode,project.samples,
                    project.hit_volume*(MIX_GAIN if mode=="mix" else 1),rate,hit_cues=cues)
        answer=input_file(voice,0.)
        filters.append(f"[{answer}:a]anull{trim},apad[answer]")
    if mode=="mix":
        filters.append("[music][answer]amix=inputs=2:weights='1 1':normalize=0,"
                       +MIX_LIMIT+"[audio]")
        audio="[audio]"
    else:
        audio="[music]" if mode=="track" else "[answer]"
    if not frame_size:
        ff.extend(["-filter_complex",";".join(filters),"-map",audio])
        if mode=="mix":
            ff.extend(["-map","[clean]","-disposition:a:0","default","-disposition:a:1","0",
                       "-metadata:s:a:0","handler_name=原曲 + 击打提示",
                       "-metadata:s:a:1","handler_name=纯原曲"])
        return ff+["-vn","-t",f"{seconds:.9f}","-c:a","aac","-ar","48000","-b:a","256k",
                   "-movflags","+faststart","-n",str(output)]
    video="0:v"
    if project.preview:
        offset=start+project.skip
        vid=input_file(project.preview,offset)
        x,y,side=inset_bounds(h)
        delay=max(0.,-offset)/rate
        clock="settb=AVTB,setpts=(PTS-STARTPTS)/"+str(rate) if rate!=1. else "setpts=PTS-STARTPTS"
        filters.extend([f"[{vid}:v]scale={side}:{side}:force_original_aspect_ratio=increase,"
                        f"crop={side}:{side},setsar=1,{clock}+{delay:.9f}/TB[inset]",
                        f"[0:v][inset]overlay=x={x}:y={y}:eof_action=pass:shortest=0[composite]"])
        video="[composite]"
    filters.append(("[0:v]" if video=="0:v" else video)+
                   "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[final]")
    ff.extend(["-filter_complex",";".join(filters),"-map","[final]","-map",audio])
    if mode=="mix":
        ff.extend(["-map","[clean]","-disposition:a:0","default","-disposition:a:1","0",
                   "-metadata:s:a:0","handler_name=原曲 + 击打提示",
                   "-metadata:s:a:1","handler_name=纯原曲"])
    ff.extend([
               "-t",f"{seconds:.9f}","-c:v","libx264","-preset","veryfast","-crf",str(crf),"-threads","6",
               "-pix_fmt","yuv420p","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709",
               "-color_range","tv","-c:a","aac","-ar","48000","-b:a","256k","-movflags","+faststart",
               "-metadata","title="+tl.info["title"]+" · Rhythm analysis",
               "-metadata","comment="+("Simai analysis" if project.preview else ENGINE + " / offline frame adapter"),
               str(output)])
    return ff


def encode(project,output,fps=120,height=1080,start=None,duration=None,crf=16,progress=None,
           film_factory=None):
    """start and duration use chart seconds. Output seconds scale by 1 / export_speed."""
    dest=new_path(output)
    if dest.suffix.lower()!=".mp4":
        raise ValueError("请使用 MP4 文件名")
    if fps not in (30,60,120) or height not in (540,720,1080) or not 10<=crf<=32:
        raise ValueError("请检查输出帧率、分辨率和 CRF")
    tl=project.tl
    begin=tl.film_start if start is None else tl.origin+float(start)
    seconds=tl.film_end-begin if duration is None else float(duration)
    if not math.isfinite(begin) or not .01-1e-9<=seconds<=21600:
        raise ValueError("片段时长不正确")
    rate=validate_speed(project.export_speed)
    active_seconds=seconds/rate if duration is not None else None
    frames=math.ceil(seconds*fps/rate-1e-7)
    seconds=frames/fps
    if progress:
        progress(0,frames)
    film=project.film(height,factory=film_factory)
    if start is not None and hasattr(film,"opening"):
        film.opening.enabled=False
    with TemporaryDirectory(dir=dest.parent,prefix=".render-") as tmp:
        work=Path(tmp)
        movie=work/"movie.mp4"
        args=command(project,work,(film.g.width,film.g.height),begin,seconds,fps,crf,movie,active_seconds,
                     include_clock=start is None)
        with (work/"encoder.log").open("wb") as log:
            with subprocess.Popen(args,stdin=subprocess.PIPE,stderr=log) as p:
                try:
                    for i in range(frames):
                        rgba=film.frame(begin+i*rate/fps)
                        p.stdin.write(memoryview(rgba).cast("B"))
                        if progress and (i+1) % max(1,fps*2)==0:
                            progress(i+1,frames)
                    p.stdin.close()
                    p.wait()
                except BrokenPipeError:
                    p.wait()
                except BaseException:
                    p.terminate()
                    raise
        if p.returncode or not movie.exists():
            raise RuntimeError("FFmpeg 导出失败\n"+(work/"encoder.log").read_text(errors="replace")[-1200:])
        actual,elapsed=imageio_ffmpeg.count_frames_and_secs(str(movie))
        if actual!=frames:
            raise RuntimeError(f"输出解码帧数 {actual}，预期 {frames}")
        if dest.exists():
            raise FileExistsError(dest)
        os.rename(movie,dest)
    if progress:
        progress(frames,frames)
    return {"file":dest.name,"frames":frames,"fps":fps,"seconds":seconds,"start":begin-tl.origin,"layout":project.layout,
            **({"disc_zoom":DISC_ZOOM} if isinstance(film,Film) else {}),
            "renderer":"external" if project.preview else ENGINE,"motion":tl.motion,
            "keep_note_speed":project.keep_note_speed,"slide_delay":tl.slide_delay,
            "pink_star_heads":project.pink_star_heads,
            "tap_speed":tl.tap_speed,"touch_speed":tl.touch_speed,"skin":tl.skin.name if tl.skin else "",
            "height":height,"width":height*16//9,"mode":project.voice(),"export_speed":rate}


def still(project,when,output,height=1080):
    path=new_path(output)
    if path.suffix.lower() not in (".png",".jpg",".jpeg"):
        raise ValueError("输出应为 PNG 或 JPEG")
    film=project.film(height)
    image=Image.fromarray(film.frame(project.tl.origin+float(when))).convert("RGB")
    if project.preview:
        offset=project.tl.origin+float(when)+project.skip
        if offset>=0:
            x,y,size=inset_bounds(height)
            block=subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin",
                "-ss",str(offset),"-protocol_whitelist","file,pipe","-i",str(project.preview),
                "-vf",f"scale={size}:{size}:force_original_aspect_ratio=increase,crop={size}:{size}",
                "-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","pipe:1"])
            if len(block)==size*size*3:
                square=Image.frombytes("RGB",(size,size),block)
                image.paste(square,(x,y))
    image.save(path,quality=97)
