"""On-demand in-memory preview for the Mac editor. No movie or audio file is written.

One line per request. The signed little-endian length prefixes either raw RGBA,
two planar float32 PCM channels, no data (EOF), or a negative-length UTF-8 error.
The editor owns the audio clock, pausing, buffering and dropping late video frames.
"""
import ctypes as ct
from functools import lru_cache
import json
import math
import mmap
import os
import struct
import subprocess

import imageio_ffmpeg
import numpy as np

from .audio import study_blocks
from .draw import Drawing
from .effects import CLOCK_KEYS, audio_blocks, schedule, SR
from .majdata import binary
from .produce import MIX_GAIN, report
from .speed import slide_level
from .tempo import validate_speed
from .video import inset_bounds
from .notes import ALL

PACKET=16384
# At most six MiB of stereo PCM, independent of chart duration and speed.
LOOP_CACHE_SAMPLES=16*SR


@lru_cache(maxsize=1)
def tempo_api():
    lib=ct.CDLL(str(binary().with_name("MaiTempo"+binary().suffix)))
    ptr,num=ct.c_void_p,ct.c_int
    for name,args,result in [
        ("create",[ct.c_double],ptr), ("delete",[ptr],None),
        ("needed",[ptr,num],num), ("push",[ptr,ptr,num,ptr,num],num)
    ]:
        f=getattr(lib,"tempo_"+name)
        f.argtypes=args
        f.restype=result
    return lib


def decoder(source,position,args):
    return subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error",
            "-threads","2","-ss",f"{max(0,position):.10f}","-protocol_whitelist","file,pipe",
            "-i",str(source),*args,"pipe:1"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)


def close_decoder(p):
    if p is not None:
        p.stdout.close()
        if p.poll() is None:
            p.terminate()
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def music_blocks(path,start,count,rate):
    # Keep the decoder and time-stretch state across adjacent pulls. A seek
    # constructs a new iterator instead, so old buffered audio cannot leak.
    dec=decoder(path,start,["-map","0:a:0","-ar",str(SR),"-ac","2","-f","f32le"])
    zeros=max(0,round(-start*SR))
    def read(n):
        nonlocal zeros
        gap=min(n,zeros)
        zeros-=gap
        raw=bytes(gap*8)+dec.stdout.read((n-gap)*8)
        if len(raw)<8*n:
            if dec.wait()!=0:
                raise RuntimeError("实时播放无法解码原曲")
            raw=raw.ljust(n*8,b"\0")
        return np.frombuffer(raw,"<f4").reshape(n,2)
    processor=None
    try:
        if rate!=1:
            lib=tempo_api()
            processor=lib.tempo_create(rate)
            if not processor:raise RuntimeError("无法启动实时变速")
        for begin in range(0,count,PACKET):
            size=min(PACKET,count-begin)
            if not processor:
                yield read(size)
                continue
            out=np.empty((size,2),"<f4")
            for i in range(0,size,4096):
                dest=out[i:i+4096]
                n=lib.tempo_needed(processor,len(dest))
                if n<0:raise RuntimeError("实时变速参数无效")
                src=read(n)
                if lib.tempo_push(processor,src.ctypes.data,n,dest.ctypes.data,len(dest)):
                    raise RuntimeError("实时变速失败")
            yield out
    finally:
        if processor:lib.tempo_delete(processor)
        close_decoder(dec)


def pcm(project,lo,hi,rate,*,cues=None):
    rate=validate_speed(rate)
    tl=project.tl
    if not -tl.pre_roll<=lo<hi<=tl.end-tl.origin+.000501:
        raise ValueError("预览时间范围无效")
    start=tl.origin+lo
    count=max(1,round((hi-lo)*SR/rate))
    seconds=count/SR
    mode=project.voice()
    music=None
    hits=None
    if mode in ("mix","track"):
        music=music_blocks(project.audio,start,count,rate)
    gain=project.hit_volume*(MIX_GAIN if mode=="mix" else 1.)
    if mode=="study":
        hits=study_blocks(tl,start,seconds,mode,project.samples,gain,rate,PACKET,hit_cues=cues)
    elif mode!="track" and gain:
        hits=audio_blocks(tl,start,seconds,project.samples,gain,rate,PACKET,cues=cues)
    try:
        for index in range(0,count,PACKET):
            n=min(PACKET,count-index)
            result=next(music)*(.71*MIX_GAIN) if music else np.zeros((n,2),"f")
            if hits:result+=next(hits)[:n]
            # Instant peak control for the monitor mix. Offline export still
            # uses its lookahead limiter and AAC safety margin.
            peak=np.abs(result)>.68
            result[peak]=np.sign(result[peak])*(.68+.26*np.tanh((np.abs(result[peak])-.68)/.26))
            yield np.ascontiguousarray(result.T,dtype="<f4")
    finally:
        if music:music.close()
        if hits:hits.close()


def loop_pcm(project,start,hi,rate,lo,*,cues=None):
    """Feed an uninterrupted sample clock across half-open [A,B) passes."""
    rate=validate_speed(rate)
    if not 0<=lo<=start<hi<=project.tl.end-project.tl.origin+.000501 or hi-lo<.01-1e-9:
        raise ValueError("循环起止时间无效")
    if cues is None and project.voice()!="track":
        cues=schedule(project.tl,project.samples,include_clock=False)
    period=round((hi-lo)*SR/rate)
    first=max(1,round((hi-start)*SR/rate))
    if period<PACKET:
        # Schedule full packets even for very short drills. The wrapped copy
        # covers a packet starting at any phase, without reopening FFmpeg.
        source=pcm(project,lo,hi,rate,cues=cues)
        try:
            one=next(source)
        finally:
            source.close()
        repeated=np.tile(one,(1,2+PACKET//period))
        pos=period-first
        while True:
            yield np.ascontiguousarray(repeated[:,pos:pos+PACKET])
            pos=(pos+PACKET)%period
    if start>lo:
        yield from pcm(project,start,hi,rate,cues=cues)
    if period<=LOOP_CACHE_SAMPLES:
        # Fill lazily so the first frame never waits for a whole music pass.
        packets=[]
        for block in pcm(project,lo,hi,rate,cues=cues):
            packets.append(block)
            yield block
        while True:
            yield from packets
    while True:
        yield from pcm(project,lo,hi,rate,cues=cues)


class Inset:
    def __init__(self,source):
        self.source=source
        self.dec=None
        self.last=None
        self.size=None

    def close(self):
        close_decoder(self.dec)
        self.dec=None
        self.last=None

    def composite(self,frame,t,height):
        if t<0:return
        x,y,size=inset_bounds(height)
        index=math.floor(t*60+1e-7)
        if self.dec is None or self.size!=size or index<self.at or index>self.at+12:
            self.close()
            self.size=size
            self.at=index-1
            self.dec=decoder(self.source,index/60,["-an","-filter_threads","1","-vf",
                f"fps=60,scale={size}:{size}:force_original_aspect_ratio=increase,crop={size}:{size}",
                "-pix_fmt","rgba","-f","rawvideo"])
        while self.at<index:
            self.last=self.dec.stdout.read(size*size*4)
            self.at+=1
            if len(self.last)!=size*size*4:
                self.last=None
                self.at=index
                break
        if self.last:
            frame[y:y+size,x:x+size]=np.frombuffer(self.last,'u1').reshape(size,size,4)


class Monitor:
    def __init__(self,p):
        self.project=p
        self.scenes={}
        self.targets={}
        self.note_rate=p.note_rate
        self.audio=None
        self.cues=None
        self.practice_cues=None
        self.inset=Inset(p.preview) if p.preview else None

    def stop(self):
        if self.audio is not None:
            self.audio.close()
            self.audio=None

    def close(self):
        self.stop()
        if self.inset:self.inset.close()
        self.scenes.clear()
        self.targets.clear()

    def request(self,line,*,region=None,slot=None):
        op,*args=line.split()
        if op in ("info","play","loop","excerpt") and self.cues is None:
            p=self.project
            self.cues=schedule(p.tl,p.samples) if p.voice()!="track" else ()
            self.practice_cues=([c for c in self.cues if c.key not in CLOCK_KEYS]
                                if p.tl.clock_times else self.cues)
        if op=="info":
            info=report(self.project,preview=True,cues=self.cues)
            return json.dumps(info,ensure_ascii=False).encode("utf-8")
        if op in ("frame","cutframe"):
            seconds,height=float(args[0]),int(args[1])
            if height not in (540,720,1080) or not math.isfinite(seconds):
                raise ValueError("预览帧参数无效")
            p=self.project
            hidden=p.hidden
            if len(args)>=5 and args[4].startswith("v="):
                hidden=int(args.pop(4)[2:])
                if hidden<0 or hidden & ~ALL or (self.inset and hidden):
                    raise ValueError("无效的谱面过滤设置")
            pink=p.pink_star_heads
            if len(args)>=5 and args[4].startswith(("pink=","red=")):
                value=args.pop(4).split("=",1)[1]
                if value not in ("0","1") or (self.inset and value=="1"):
                    raise ValueError("无效的星星头颜色设置")
                pink=value=="1"
            # The audio clock and the video workers run independently.
            # Carry both motion settings on every frame, including paused seeks.
            if len(args) in (4,5):
                rate,delay=validate_speed(float(args[2])),slide_level(args[3])
            elif len(args) in (2,3):
                rate,delay=self.note_rate,p.tl.slide_delay
            else:
                raise ValueError("预览帧参数无效")
            if self.inset and (rate!=1 or delay):
                raise ValueError("外部视频中的谱面流速和星星流速无法调整")
            if height not in self.scenes:
                self.scenes[height]=p.film(height,note_rate=rate)
            scene=self.scenes[height]
            scene.opening.enabled=op=="frame" and bool(p.tl.clock_times)
            # Only render into a slot explicitly leased by the editor. A raw
            # request (including ring exhaustion) must not touch a GPU lease.
            if region is not None:
                if slot not in self.targets:
                    stride=height*(height*16//9)*4
                    self.targets[slot]=Drawing(height,region,slot*stride)
                scene.g=self.targets[slot]
            elif scene.g.shared:
                scene.g=Drawing(height)
            if scene.stage:
                scene.stage.hidden=hidden
                scene.stage.pink_star_heads=pink
                scene.stage.set_note_rate(rate)
                if scene.stage.slide_delay!=delay:
                    scene.stage.set_slide_delay(delay)
            t=p.tl.origin+seconds
            frame=scene.frame(t)
            if self.inset:self.inset.composite(frame,t+p.skip,height)
            return memoryview(frame).cast("B")
        if op=="stop":
            self.stop()
            if self.inset:self.inset.close()
            for scene in self.scenes.values():
                if scene.stage:scene.stage.discard_rasters()
            return b""
        if op in ("play","loop","excerpt"):
            self.stop()
            if self.project.keep_note_speed:
                self.note_rate=validate_speed(float(args[2]))
            render=loop_pcm if op=="loop" else pcm
            cues=self.cues if op=="play" else self.practice_cues
            self.audio=render(self.project,*map(float,args),cues=cues)
        if op in ("play","loop","excerpt","next"):
            data=next(self.audio,None) if self.audio is not None else None
            return b"" if data is None else memoryview(data).cast("B")
        raise ValueError("未知的预览指令")


def _frame_memory():
    """Map the editor's private six-frame ring. CLI streams stay raw."""
    name=os.environ.pop("MAI_PREVIEW_SHM","")
    if not name.startswith("/mrs_"):
        return None
    import _posixshmem
    fd=_posixshmem.shm_open(name,os.O_RDWR)
    try:
        height=int(os.environ.get("MAI_PREVIEW_HEIGHT","1080"))
        if height not in (540,720,1080):
            raise ValueError("预览缓冲区高度无效")
        region=mmap.mmap(fd,height*(height*16//9)*4*6,access=mmap.ACCESS_WRITE)
        _posixshmem.shm_unlink(name)
        return region
    finally:
        os.close(fd)


def serve(project,requests,pipe):
    monitor=Monitor(project)
    shared=_frame_memory()
    try:
        height=int(os.environ.get("MAI_PREVIEW_HEIGHT","0")) if shared is not None else 0
        for line in requests:
            if line.strip()=="quit":break
            try:
                args=line.split() if shared is not None and line.startswith(("frame ","cutframe ")) else ()
                if len(args) in (4,6,7,8) and "=" not in args[-1]:
                    slot=int(args[-1])
                    if not 0<=slot<6:raise ValueError("预览缓冲区无效")
                    if height:
                        if int(args[2])!=height:
                            raise ValueError("预览帧与缓冲区分辨率不符")
                        monitor.request(line,region=shared,slot=slot)
                    else:
                        # Older editors used a fixed 1080p stride even at 720p.
                        raw=monitor.request(line)
                        offset=1920*1080*4*slot
                        shared[offset:offset+len(raw)]=raw
                    data=b""
                else:
                    data=monitor.request(line)
                size=len(data)
            except Exception as exc:
                monitor.stop()
                data=(str(exc) or type(exc).__name__).encode("utf-8")
                size=-len(data)
            pipe.write(struct.pack("<i",size))
            if data:pipe.write(data)
            pipe.flush()
    except BrokenPipeError:
        pass
    finally:
        monitor.close()
        if shared is not None:shared.close()
