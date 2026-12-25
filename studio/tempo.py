"""Offline, pitch-preserving stereo music stretch for the movie export clock."""
import ctypes as ct
from functools import lru_cache
import math
import subprocess
import imageio_ffmpeg
import numpy as np
from .majdata import binary
from .effects import SR


def validate_speed(rate):
    rate=float(rate)
    if not math.isfinite(rate) or not .25<=rate<=4.:
        raise ValueError("导出倍速应在 0.25 到 4.00 之间")
    return rate


@lru_cache(maxsize=1)
def native():
    path=binary().with_name("MaiTempo"+binary().suffix)
    if not path.exists():
        raise RuntimeError("未找到变速音频库，请执行 python studio/native/tempo/build.py")
    fn=ct.CDLL(str(path)).stretch_music
    fn.argtypes=[ct.c_void_p,ct.c_int64,ct.c_int64,ct.c_void_p,ct.c_int64,ct.c_double]
    fn.restype=ct.c_int
    return fn


def stretch(src,offset,out,rate):
    for arr in (src,out):
        if arr.ndim!=2 or arr.shape[1]!=2 or arr.dtype!=np.float32 or not arr.flags.c_contiguous:
            raise ValueError("变速需要双声道连续浮点采样")
    if not out.flags.writeable or np.shares_memory(src,out):
        raise ValueError("输出缓冲区须独立且可写")
    if native()(src.ctypes.data,len(src),offset,out.ctypes.data,len(out),validate_speed(rate)):
        raise RuntimeError("音乐变速处理失败")


def music_file(project,work,start,seconds):
    # Keep real music on either side of a seek to avoid a clipped first attack.
    # Files are mapped in blocks, keeping long slow exports out of Python's heap.
    rate=project.export_speed
    first=round(start*SR)
    seek=max(0,first-SR//5)
    count=round(seconds*SR)
    span=max(0.,(first-seek+count*rate)/SR+.2)
    raw=work/"source.f32"
    dst=work/"stretched.f32"
    if span>0 and seek/SR<project.track_seconds:
        cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error","-xerror",
             "-ss",f"{seek/SR:.10f}","-protocol_whitelist","file,pipe","-i",str(project.audio),
             "-map","0:a:0","-t",f"{span:.10f}","-ac","2","-ar",str(SR),"-f","f32le",str(raw)]
        subprocess.run(cmd,check=True)
    if not raw.exists() or not raw.stat().st_size:
        with dst.open("wb") as f:
            f.truncate(count*8)
        return dst
    data=np.memmap(raw,mode="r",dtype="<f4").reshape(-1,2)
    dest=np.memmap(dst,mode="w+",dtype="<f4",shape=(count,2))
    stretch(data,first-seek,dest,rate)
    dest.flush()
    del data,dest
    raw.unlink()
    return dst
