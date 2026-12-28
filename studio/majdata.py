"""Typed bridge to the project-local, pinned MajdataPlay frame library."""
import ctypes as ct
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
import platform
import weakref

REVISION = "6d25b0b2f13987bea4e2ce6fc6172880ff687c4b"
ENGINE = "MajdataPlay · " + REVISION[:7]
F = ct.c_float
I = ct.c_int
H = ct.c_void_p
P = ct.POINTER(F)
Buffer = F*16


def binary():
    os_id, suffix = {"Darwin":("osx",".dylib"), "Linux":("linux",".so"),
                     "Windows":("win",".dll")}[platform.system()]
    arch = {"x86_64":"x64", "amd64":"x64", "arm64":"arm64",
            "aarch64":"arm64"}[platform.machine().lower()]
    return Path(__file__).parent/"native"/(os_id+"-"+arch)/("MajdataFrames"+suffix)


@lru_cache(maxsize=1)
def backend():
    path = binary()
    if not path.is_file():
        raise RuntimeError(f"缺少本机 MajdataPlay 离屏库 {path.name}，请运行 python majdata/build.py")
    lib = ct.CDLL(str(path))

    def bind(name, result, *args):
        func = getattr(lib, "mp_"+name)
        func.argtypes = args
        func.restype = result
        return func

    if bind("abi", I)() != 3:
        raise RuntimeError("MajdataPlay 离屏库版本不匹配")
    D = ct.c_double
    bind("scale", None, F, D, D, D, D, D, ct.POINTER(D))
    bind("metrics", None, F, F, P)
    bind("tap", None, I, F, F, F, F, F, P)
    bind("hold", None, I, F, F, F, F, P)
    bind("touch", None, I, F, F, F, P)
    bind("each", F, F, F)
    bind("create", H, ct.c_char_p, F, P)
    bind("rotation", F, H, F)
    bind("describe", None, H, I, P)
    bind("slide", I, H, F, F, F, F, F, P)
    bind("drop", None, H)
    bind("error", None, ct.c_char_p, I)
    return lib


@lru_cache(maxsize=1500)
def metrics(tap, touch):
    buf = Buffer()
    backend().mp_metrics(tap, touch, buf)
    return tuple(buf[:5])


def playback_chart(chart, rate):
    """Project note timing once, leaving audio, analysis and seeking in source seconds.

    The native method is MajdataPlay's SimaiProcessExtensions.Scale. Its rate
    parameter is float32, so the stage must use that exact same divisor too.
    """
    if not .25 <= rate <= 4.:
        raise ValueError("播放倍速应在 0.25 到 4.00 之间")
    rate = F(rate).value
    if rate == 1.:
        return chart, rate
    scale = backend().mp_scale
    row = (ct.c_double * 5)()

    def timing(t=0., bpm=0., hold=0., wait=0., travel=0.):
        scale(rate, t, bpm, hold, wait, travel, row)
        return row[:]

    tempos = []
    for t, beat, bpm in chart.tempos:
        at, scaled_bpm, *_ = timing(t, bpm)
        tempos.append((at, beat, scaled_bpm))
    events = []
    for e in chart.events:
        hits = tuple(replace(h, length=timing(hold=h.length)[2]) if h.length else h
                     for h in e.hits)
        events.append(replace(e, time=timing(e.time)[0], hits=hits))
    slides = []
    for s in chart.slides:
        head, _, _, wait, travel = timing(s.head, wait=s.wait, travel=s.duration)
        # Explicitly timed chains use each leg's share of the total travel.
        legs = tuple(replace(leg, seconds=timing(travel=leg.seconds)[4]) if leg.seconds else leg
                     for leg in s.legs)
        slides.append(replace(s, head=head, wait=wait, duration=travel, legs=legs))
    return replace(chart, tempos=tempos, events=events, slides=slides,
                   end=timing(chart.end)[0]), rate


def last_error():
    msg = ct.create_string_buffer(1024)
    backend().mp_error(msg, len(msg))
    return msg.value.decode("utf-8", errors="replace").splitlines()[0]


def sensor_id(pad):
    if pad.startswith("C"):
        return 16
    return {"A":0, "B":8, "D":17, "E":25}[pad[0]] + int(pad[1])-1


def segment(leg):
    return f"{leg.start}{leg.shape}{leg.via or ''}{leg.end}"


class SlidePath:
    """A native slide and its immutable arrow, guide and sensor descriptions."""
    def __init__(self, slide):
        self.source = slide
        self.description = "/".join(map(segment, slide.legs))
        self.wifi = slide.legs[0].shape == "w"
        self.lib = lib = backend()
        b = Buffer()
        self.id = lib.mp_create(self.description.encode("ascii"), slide.duration, b)
        if not self.id:
            raise ValueError(f"MajdataPlay 无法绘制 {self.description}，{last_error()}")
        self.finalize = weakref.finalize(self, lib.mp_drop, self.id)
        self.rotation = b[3]
        self.predefined = bool(b[4])

        def table(index):
            count = int(b[index])
            data = (F*(count*4))()
            lib.mp_describe(self.id, index, data)
            return tuple(tuple(data[i:i+4]) for i in range(0,count*4,4))

        self.arrows, self.guides, self.areas = map(table, range(3))
        self.knots = []
        # Only an explicitly timed chain overrides the default guide clock.
        # Identify each join in the upstream pose sequence in order (the path
        # may revisit the same key). All interpolation remains in OnUpdate.
        if len(slide.legs)>1 and all(leg.seconds>0 for leg in slide.legs):
            from .geometry import button
            self.knots=[(0,0.)]
            elapsed=0.
            for leg in slide.legs[:-1]:
                target=button(leg.end)*4.8
                elapsed+=leg.seconds
                join=next((j for j in range(self.knots[-1][0]+1,len(self.guides)-1)
                           if abs(complex(self.guides[j][0],-self.guides[j][1])-target)<1e-4),None)
                if join is None:
                    raise ValueError(f"无法定位串联滑条折点 {self.description}")
                self.knots.append((join,elapsed/slide.duration))
            self.knots.append((len(self.guides)-1,1.))

    def retime(self,slide):
        # Scale changes every leg by the same factor. Their shares, the
        # geometry and the native judge areas stay valid across speed changes.
        if self.source is slide:
            return
        self.source=slide
        self.rotation=self.lib.mp_rotation(self.id,slide.duration)

    def frame(self, age, speed, offset, result=None):
        b = result if result is not None else Buffer()
        s = self.source
        # Align exact rational beat boundaries to the same float32 addition
        # performed by SlideBase. A double-rounded 2/3 + 1/6 otherwise leaves
        # the last arrows visible for an extra frame at 120 Hz.
        if abs(age-s.wait-s.duration)<1e-9:
            age=F(s.wait).value+F(s.duration).value
        elif abs(age-s.wait)<1e-9:
            age=s.wait
        elif self.knots and s.wait<age<s.wait+s.duration:
            u=(age-s.wait)/s.duration
            for (i,a),(j,c) in zip(self.knots,self.knots[1:]):
                if u<=c:
                    age=s.wait+s.duration*(i+(j-i)*(u-a)/(c-a))/(len(self.guides)-1)
                    break
        if self.lib.mp_slide(self.id, age, s.wait, s.duration, speed, offset, b):
            raise ValueError(f"MajdataPlay 滑条 {self.description} 更新失败，{last_error()}")
        return b
