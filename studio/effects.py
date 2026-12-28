"""Play the user's MajdataPlay SFX at chart-sample precision."""
from functools import lru_cache
from bisect import bisect_left
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, BadZipFile
from io import BytesIO
from typing import NamedTuple, Optional
import math
import subprocess
import wave

import imageio_ffmpeg
import numpy as np

SR = 48000
MAX_SECONDS = 8
FORMATS = (".wav", ".flac", ".ogg", ".mp3", ".m4a")
BANK = Path(__file__).with_name("assets")/"SFX"
# MajdataPlay SettingDefaults.Volume relative to track level 1.00.
# In mix mode the music stem itself is trimmed to .71 before the master gain.
GAINS = {key: .3*.71 for key in ("tap_perfect","tap_ex","touch","break_tap","break",
                                 "slide","slide_break_start","slide_break_slide",
                                 "touch_hold_riser","touch_hanabi")}
GAINS["answer"] = .8*.71
CLOCK_KEYS = ("answer_clock","clock")
NAMES = set(GAINS) | {"tap", "each", "hold", "release", "slide_end", "star",
                      "firework", "fire", "thold", "exring", *CLOCK_KEYS}
SUPPORTED = {name+suffix for name in NAMES for suffix in FORMATS}


class PackedSample(NamedTuple):
    name: str
    data: bytes

    @property
    def suffix(self):
        return Path(self.name).suffix

    def read_bytes(self):
        return self.data


def archived_sfx(archive, allow_flat=False):
    files={}
    for entry in archive.infolist():
        p=PurePosixPath(entry.filename.replace("\\","/").lower())
        if p.is_absolute() or ".." in p.parts or "__macosx" in p.parts:
            continue
        if p.name not in SUPPORTED or entry.is_dir():
            continue
        if p.parent.name not in ("sfx","sounds") and not (allow_flat and len(p.parts)==1):
            continue
        if entry.flag_bits&1 or entry.file_size>8*1024**2:
            raise ValueError(f"不支持超过 8 MB 或加密的音效文件 {p.name}")
        if p.stem in files:
            raise ValueError(f"压缩包内有多份音效 {p.stem}")
        files[p.stem]=PackedSample(PurePosixPath(entry.filename).name,archive.read(entry))
    return files


def library(folder):
    folder = Path(folder)
    if folder.is_file() and folder.suffix.lower()==".zip":
        try:
            with ZipFile(folder) as z:
                return archived_sfx(z,True)
        except BadZipFile as exc:
            raise ValueError("击打音效 ZIP 校验失败") from exc
    if not folder.is_dir():
        raise ValueError("请选择本地击打音效目录")
    files = {}
    for child in ("SFX","StreamingAssets/SFX","Assets/StreamingAssets/SFX"):
        if (folder/child).is_dir():
            folder=folder/child
            break
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if not p.is_file() or p.name.lower() not in SUPPORTED:
            continue
        key = p.stem.lower()
        if key not in files or FORMATS.index(p.suffix.lower()) < FORMATS.index(files[key].suffix.lower()):
            files[key] = p
    return files


@lru_cache(maxsize=1)
def bundled():
    """Local builds may bundle a fallback bank. Individual slots are optional."""
    return library(BANK) if BANK.is_dir() else {}


@lru_cache(maxsize=48)
def load_sample(path, mod, size):
    packed=isinstance(path,PackedSample)
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(BytesIO(path.data) if packed else str(path), "rb") as w:
                if (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, SR) and w.getnframes():
                    buf = w.readframes(MAX_SECONDS*SR)
                    if len(buf) == min(MAX_SECONDS*SR, w.getnframes())*4:
                        return np.frombuffer(buf, "<i2").reshape(-1, 2).astype("f")/32768
        except (wave.Error, EOFError):
            pass
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-xerror",
            "-protocol_whitelist", "file,pipe", "-i", "pipe:0" if packed else str(path), "-t", str(MAX_SECONDS),
            "-map", "0:a:0", "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"]
    try:
        data = subprocess.check_output(args, input=path.data if packed else None,stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"音效文件无法解码 {path.name}") from exc
    y = np.frombuffer(data, dtype="<f4").reshape(-1, 2)
    if not len(y) or not np.isfinite(y).all():
        raise ValueError(f"无效的音效文件 {path.name}")
    return y


def sound(path):
    if isinstance(path,PackedSample):
        return load_sample(path,0,len(path.data))
    stat = path.stat()
    return load_sample(path, stat.st_mtime_ns, stat.st_size)


class Cue(NamedTuple):
    at: int
    key: str
    gain: float
    local: bool
    until: Optional[int] = None


def schedule(tl, files=None, *, include_clock=True):
    """One voice per sound slot and PCM sample, including unmerged chart hits.

    A simultaneous TOUCH and TAP use independent voices. A pair of identical
    TAPs has one attack. A hold tail coinciding with a new head follows the
    same rule. The rhythm strip's visual merging and hiding are irrelevant.
    """
    files = files or {}
    slots = {}
    onsets = set()
    replaced = set()
    if include_clock and tl.clock_times:
        key=next((name for name in CLOCK_KEYS if name in files),None)
        if key:
            for t in tl.clock_times:
                at=round(t*SR)
                slots[at,key]=Cue(at,key,GAINS["answer"]*tl.answer_volume,True)

    def put(at, key, *aliases, until=None, volume=None, primary=False):
        local = next((k for k in (*aliases, key) if k in files), None)
        name = local or key
        gain = GAINS[key] if volume is None else volume
        if primary and local:
            replaced.add(at)
        # The end sound of a break slide can coincide with a break head.
        # Keep one reward. If held touches overlap, retain the longer gate.
        old = slots.get((at, name))
        if old is None or (until or 0) > (old.until or 0):
            slots[at, name] = Cue(at, name, gain, bool(local), until)

    def attack(at, h, chord):
        if h.brk:
            put(at, "break_tap", primary=True)
            put(at, "break", primary=True)
        elif h.touch:
            put(at, "touch", primary=True)
        elif h.ex:
            if "exring" in files and "tap_ex" not in files:
                put(at, "tap_perfect", "tap", primary=True)
                put(at, "tap_ex", "exring", volume=.28, primary=True)
            else:
                put(at, "tap_ex", primary=True)
        else:
            options = []
            if h.star:
                options.append("star")
            if chord:
                options.append("each")
            if "tap_perfect" not in files:
                options.append("tap")
            put(at, "tap_perfect", *options, primary=True)

    for event in tl.chart.events:
        at = round(event.time*SR)
        onsets.add(at)
        for h in event.hits:
            attack(at, h, len(event.hits) > 1)
            end = at
            if h.held and h.length > 0:
                end = round((event.time+h.length)*SR)
                if end-at >= SR//60:
                    onsets.add(end)
                    aliases = ["release", "hold"]
                    if h.touch and "thold" in files:
                        aliases.append("touch")
                    if "tap_perfect" not in files:
                        aliases.append("tap")
                    put(end, "tap_perfect", *aliases, primary=True)
                if h.touch and end > at:
                    put(at, "touch_hold_riser", "thold", until=end)
            if h.fire:
                put(end, "touch_hanabi", "firework", "fire")
    for at in sorted(onsets):
        # Preserve single-file custom replacements without introducing a
        # second, unrelated attack. An explicit answer.wav is always honoured.
        if "answer" in files or at not in replaced:
            put(at, "answer", volume=GAINS["answer"]*tl.answer_volume)
    for s in tl.chart.slides:
        at, end = round((s.head+s.wait)*SR), round(s.end*SR)
        if s.brk:
            put(at, "slide_break_start", *(["slide"] if "slide_break_start" not in files else []))
            put(end, "slide_break_slide", *(["slide_end"] if "slide_break_slide" not in files else []))
            put(end, "break")
        else:
            put(at, "slide")
            if "slide_end" in files:
                put(end, "slide_end", volume=.28)
    return sorted(slots.values())


def events(tl, files=None):
    """Public cue list retained for earlier tools."""
    return [(e.at, e.key, e.gain, e.local) for e in schedule(tl, files)]


def audio_blocks(tl, start, duration, files=None, volume=1., rate=1., block_size=4*SR,*,cues=None):
    begin = round(start*SR)
    length = math.ceil(duration*SR)
    clips = {}
    pending = []
    if not volume:
        cues=()
    elif cues is None:
        cues=schedule(tl,files)
    # Seeking needs only the preceding sample tails, not the whole chart.
    pointer=bisect_left(cues,(math.floor(begin-MAX_SECONDS*SR*rate),))
    for lo in range(0, length, block_size):
        hi = min(length, lo+block_size)
        buf = np.zeros((hi-lo, 2), np.float32)
        # Only materialise voices that can reach this block. A seek or a short
        # practice loop shouldn't decode every later sound in the song.
        while pointer<len(cues):
            cue=cues[pointer]
            i=round((cue.at-begin)/rate)
            if i>=hi:
                break
            pointer+=1
            if i<=lo-MAX_SECONDS*SR or not cue.gain:
                continue
            gate=None if cue.until is None else round((cue.until-begin)/rate)-i
            if gate is not None and (gate<=0 or i+gate<=lo):
                continue
            path=files[cue.key] if cue.local else bundled().get(cue.key)
            if path is None:
                raise ValueError(f"缺少击打音效 {cue.key}，请选择音效目录或 ZIP（--sounds），"
                                 "也可放入曲库的 sounds/sfx 或将击打音量设为 0。")
            if path not in clips:
                clips[path]=sound(path)
            data=clips[path]
            if i+len(data)<=lo:
                continue
            fade=0
            if gate is not None and len(data)>gate:
                data=data[:gate]
                fade=min(len(data),round(.012*SR))
            pending.append((i,data,volume*cue.gain,fade))
        tails=[]
        for at,data,gain,fade in pending:
            if at+len(data)>hi:
                tails.append((at,data,gain,fade))
            x, y = max(at, lo), min(at+len(data), hi)
            if x < y:
                part=data[x-at:y-at]
                release=at+len(data)-fade
                if fade and y>release:
                    part=part.copy()
                    envelope=np.linspace(1,0,fade,dtype="f")
                    a=max(x,release)
                    part[a-x:]*=envelope[a-release:y-release,None]
                buf[x-lo:y-lo] += part*gain
        pending=tails
        high = np.abs(buf) > .64
        buf[high] = np.sign(buf[high])*(.64+.19*np.tanh((np.abs(buf[high])-.64)/.19))
        yield buf


def write_hits(w, tl, start, duration, files, volume, rate=1., *, cues=None):
    for buf in audio_blocks(tl, start, duration, files, volume, rate, cues=cues):
        w.writeframesraw((buf*32767).astype("<i2").tobytes())
