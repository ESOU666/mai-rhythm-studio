"""Simai reader. Keep exact musical time through tokenization, then index in seconds."""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path
import re


@dataclass(frozen=True)
class Leg:
    start: int
    shape: str
    end: int
    via: int = 0
    seconds: float = 0.


@dataclass(frozen=True)
class Slide:
    head: float
    wait: float
    duration: float
    legs: tuple
    brk: bool
    star: bool

    @property
    def end(self):
        return self.head + self.wait + self.duration


@dataclass(frozen=True)
class Hit:
    pad: str
    touch: bool
    star: bool
    brk: bool
    ex: bool
    fire: bool
    held: bool
    length: float
    code: str


@dataclass(frozen=True)
class Event:
    id: int
    time: float
    beat: float
    hits: tuple
    cell: int
    pseudo: bool


@dataclass
class Chart:
    fields: dict
    difficulty: int
    tempos: list
    events: list
    slides: list
    end: float
    warnings: list

    def __post_init__(self):
        self.changes = [p[0] for p in self.tempos]
        self.beats = [p[1] for p in self.tempos]
        self.times = [e.time for e in self.events]
        self.holds = [(e.time, h) for e in self.events for h in e.hits if h.held]
        self.last_sound = max([e.time + h.length for e in self.events for h in e.hits]
                              + [s.end for s in self.slides])

    def tempo_index(self, seconds):
        return max(0, bisect_right(self.changes, seconds) - 1)

    def beat(self, seconds):
        t, b, bpm = self.tempos[self.tempo_index(seconds)]
        return b + (seconds-t)*bpm/60

    def sec(self, beat):
        t, b, bpm = self.tempos[max(0, bisect_right(self.beats, beat)-1)]
        return t + (beat-b)*60/bpm

    def count(self):
        taps = holds = touches = breaks = 0
        for e in self.events:
            for h in e.hits:
                if h.brk:
                    breaks += 1
                elif h.held:
                    holds += 1
                elif h.touch:
                    touches += 1
                else:
                    taps += 1
        slide_breaks = sum(s.brk for s in self.slides)
        slides = len(self.slides)-slide_breaks
        breaks += slide_breaks
        return dict(tap=taps, hold=holds, slide=slides, touch=touches, brk=breaks,
                    total=taps+holds+touches+breaks+slides)


def read_text(file):
    return decode_text(Path(file).read_bytes())


def decode_text(data):
    for encoding in ("utf-8-sig", "cp932", "gb18030"):
        try:
            return data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    raise ValueError(f"谱面编码无法识别，请另存为 UTF-8：{file}")


def fields(text):
    text = text.replace("\r\n","\n").replace("\r","\n")
    parts = re.split(r"(?:^|\n)[ \t]*&([a-zA-Z_0-9]+)[ \t]*=", text.lstrip("\ufeff"))
    return {k.lower(): v.strip() for k, v in zip(parts[1::2], parts[2::2])}


def levels(data):
    return [n for n in range(1, 8) if data.get(f"inote_{n}", "").strip() not in ("", "E")]


def preferred_slot(data):
    """Project defaults for newly imported songs. An explicit slot always wins."""
    available=levels(data)
    if not available:
        raise ValueError("没有找到可用的谱面和难度")
    if data.get("shortid","").zfill(6)=="011663" and 6 in available:
        return 6
    return 5 if 5 in available else available[-1]


def number(s, zero=False):
    v = F(s)
    if v < 0 or (v == 0 and not zero):
        raise ValueError(f"无效时长或速率 {s}")
    return v


def duration(text, bpm):
    """Seconds to launch and seconds on the path (or the hold length)."""
    wait = None
    if "##" in text:
        delay, text = text.split("##", 1)
        wait = number(delay, True)
    if "#" in text:
        rate, text = text.split("#", 1)
        if rate:
            bpm = number(rate)
    if ":" in text:
        div, count = text.split(":")
        length = 240 * number(count, True) / (bpm * number(div))
    else:
        length = number(text, True)
    return float(60/bpm if wait is None else wait), float(length)


LEG = re.compile(r"(pp|qq|V|[-<>^vpqszw])([1-8])([1-8]?)(?:\[([^\]]+)\])?(b?)")
PAD = re.compile(r"([ABDE][1-8]|C[12]?|[1-8])([bxhf@$!?]*)")


def slide_path(tail, pad, time, bpm, has_star):
    tail = re.sub(r"([1-8])b(\[[^\]]+\])",r"\1\2b",tail)
    here = int(pad)
    legs, durations = [], []
    pos, brk = 0, False
    while pos < len(tail):
        match = LEG.match(tail, pos)
        if not match:
            raise ValueError("滑条形状或时长有误 "+tail)
        shape, target, third, spec, suffix = match.groups()
        if bool(third) != (shape == "V"):
            raise ValueError("V 形需指定折点与终点 "+tail)
        via, end = (int(target), int(third)) if third else (0, int(target))
        if spec:
            durations.append(duration(spec, bpm))
        legs.append(Leg(here, shape, end, via, durations[-1][1] if spec else 0.))
        pos, here = match.end(), end
        brk |= bool(suffix)
    if not legs or not durations or not legs[-1].seconds or len(durations) not in (1,len(legs)):
        raise ValueError("滑条缺少时长或串联时长不全 "+tail)
    return Slide(time, durations[0][0], sum(v[1] for v in durations), tuple(legs), brk, has_star)


def note(token, time, bpm, slides):
    m = PAD.match(token)
    if not m:
        raise ValueError("无法识别音符 "+token)
    pad, flags = m.groups()
    tail = token[m.end():]
    touch, held = pad[0].isalpha(), "h" in flags
    star, length = "$" in flags, 0.
    if held:
        if tail:
            spec = re.fullmatch(r"\[([^\]]+)\]([fxb]*)",tail)
            if not spec:
                raise ValueError("长按时长有误 "+token)
            length = duration(spec[1],bpm)[1]
            flags += spec[2]
    elif tail:
        if touch:
            raise ValueError("Touch 不支持滑条 "+token)
        star = "@" not in flags
        for branch in tail.split("*"):
            slides.append(slide_path(branch, pad, time, bpm, "?" not in flags))
        if "!" in flags or "?" in flags:
            return None
    return Hit(pad, touch, star, "b" in flags, "x" in flags, "f" in flags, held, length, token)


def parse(text, difficulty=5, shift=0., strict=True):
    meta = fields(text)
    if difficulty not in levels(meta):
        raise ValueError(f"找不到难度 {difficulty}，文件中的非空难度为 {levels(meta)}")
    body = re.sub(r"\|\|[^\r\n]*", "", meta[f"inote_{difficulty}"])
    body = re.sub(r"\s+", "", body)
    # A new grid after an unterminated note is ambiguous. A repair must be visible.
    warnings = []

    def warn(message):
        if strict:
            raise ValueError(message)
        warnings.append(message)

    body, fixes = re.subn(r"(?<=[1-8bxf\]])(?=[({])", ",", body)
    if fixes:
        warn(f"{fixes} 处音符紧接 BPM 或分音指令，补入分隔逗号")
    time = F(meta.get("first") or "0") + F(str(shift))
    beat, bpm, div, fixed = F(0), None, None, None
    tempos, raw, slides = [], {}, []
    cells = body.split(",")
    for index, cell in enumerate(cells, 1):
        if cell == "E" or (index == len(cells) and not cell):
            break
        try:
            while cell.startswith(("(", "{")):
                bpm_change = cell.startswith("(")
                j = cell.index(")" if bpm_change else "}")
                arg, cell = cell[1:j], cell[j+1:]
                if bpm_change:
                    bpm = number(arg)
                    if tempos and tempos[-1][0] == time:
                        tempos.pop()
                    if not tempos or tempos[-1][-1] != bpm:
                        tempos.append((time, beat, bpm))
                elif arg.startswith("#"):
                    fixed = number(arg[1:])
                else:
                    div, fixed = number(arg), None
            if cell == "E":
                break
            if not bpm:
                raise ValueError("谱面需要初始 BPM")
            if not div and not fixed:
                warn("缺少初始分音，暂用四分音符")
                div = F(4)
            step = fixed*bpm/60 if fixed else 4/div
            if cell:
                for j, group in enumerate(cell.split(chr(96))):
                    delay = F(j,32)
                    at = time + delay * 60 / bpm
                    for part in group.split("/"):
                        if not part:
                            warn(f"第 {index} 格存在空的同时押，忽略空项")
                            continue
                        if re.fullmatch(r"[1-8]{2,}",part):
                            parts = list(part)
                        elif re.fullmatch(r"(?:[1-8][bhx]*(?:\[[^\]]+\])?){2,}", part):
                            warn(f"第 {index} 格含未分隔音符 {part}，按同押处理")
                            parts = re.findall(r"[1-8][bhx]*(?:\[[^\]]+\])?",part)
                        elif part in ("b", "x", "f"):
                            warn(f"第 {index} 格孤立修饰符 {part}，按空拍处理")
                            continue
                        else:
                            parts = [part]
                        for token in parts:
                            hit = note(token, float(at), bpm, slides)
                            if hit:
                                raw.setdefault(at, (beat+delay, [], index, bool(j)))[1].append(hit)
            beat += step
            time += step * 60 / bpm
        except (ValueError,ZeroDivisionError) as exc:
            raise ValueError(f"第 {index} 格 {cell[:70]!r}，{exc}") from exc
    if not raw:
        raise ValueError("谱面没有起音")
    events = [Event(i, float(t), float(b), tuple(hits), idx, fake)
              for i, (t,(b,hits,idx,fake)) in enumerate(sorted(raw.items()), 1)]
    return Chart(meta, difficulty, [tuple(map(float,p)) for p in tempos], events,
                 sorted(slides,key=lambda s:s.head), float(time), warnings)
