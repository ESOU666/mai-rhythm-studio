"""On-demand in-memory preview for the Mac editor. No movie or audio file is written.

One line per request. The signed little-endian length prefixes either raw RGBA,
two planar float32 PCM channels, no data (EOF), or a negative-length UTF-8 error.
The editor owns the audio clock, pausing, buffering and dropping late video frames.
"""
import ctypes as ct
from functools import lru_cache
import math
import mmap
import os
import struct
import subprocess

import imageio_ffmpeg
import numpy as np

from .audio import study_blocks
from .effects import audio_blocks, SR
from .focus import FocusFilm
from .majdata import binary
from .produce import MIX_GAIN
from .tempo import validate_speed
from .video import Film, inset_bounds

PACKET=16384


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


def pcm(project,lo,hi,rate):
    rate=validate_speed(rate)
    tl=project.tl
    if not 0<=lo<hi<=tl.end-tl.origin+.000501:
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
        hits=study_blocks(tl,start,seconds,mode,project.samples,gain,rate,PACKET)
    elif mode!="track":
        hits=audio_blocks(tl,start,seconds,project.samples,gain,rate,PACKET)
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


class Inset:
    def __init__(self,source):
        self.source=source
        self.dec=None
        self.last=None
        self.size=None

    def close(self):
        close_decoder(self.dec)
        self.dec=None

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
        self.audio=None
        self.inset=Inset(p.preview) if p.preview else None

    def stop(self):
        if self.audio is not None:
            self.audio.close()
            self.audio=None

    def close(self):
        self.stop()
        if self.inset:self.inset.close()

    def request(self,line):
        op,*args=line.split()
        if op=="frame":
            seconds,height=float(args[0]),int(args[1])
            if height not in (540,720,1080) or not math.isfinite(seconds):
                raise ValueError("预览帧参数无效")
            p=self.project
            if height not in self.scenes:
                cls=Film if p.layout=="rhythm" else FocusFilm
                self.scenes[height]=cls(p.tl,height,p.artwork,bool(self.inset))
            t=p.tl.origin+seconds
            frame=self.scenes[height].frame(t)
            if self.inset:self.inset.composite(frame,t+p.skip,height)
            return memoryview(frame).cast("B")
        if op=="stop":
            self.stop()
            return b""
        if op=="play":
            self.stop()
            self.audio=pcm(self.project,*map(float,args))
        if op in ("play","next"):
            data=next(self.audio,None) if self.audio is not None else None
            return b"" if data is None else memoryview(data).cast("B")
        raise ValueError("未知的预览指令")


def _frame_memory():
    """Map the editor's private, single-frame transport. CLI streams stay raw."""
    name=os.environ.pop("MAI_PREVIEW_SHM","")
    if not name.startswith("/mrs_"):
        return None
    import _posixshmem
    fd=_posixshmem.shm_open(name,os.O_RDWR)
    try:
        region=mmap.mmap(fd,1920*1080*4*6,access=mmap.ACCESS_WRITE)
        _posixshmem.shm_unlink(name)
        return region
    finally:
        os.close(fd)


def serve(project,requests,pipe):
    monitor=Monitor(project)
    shared=_frame_memory()
    try:
        for line in requests:
            if line.strip()=="quit":break
            try:
                data=monitor.request(line)
                size=len(data)
                if shared is not None and line.startswith("frame ") and len(line.split())==4:
                    slot=int(line.split()[-1])
                    if not 0<=slot<6:raise ValueError("预览缓冲区无效")
                    offset=1920*1080*4*slot
                    shared[offset:offset+size]=data
                    data=b""
                    size=0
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
        if shared is not None:shared.close()
        monitor.close()
