"""Analysis, annotations and conversion between the song, film and segment clocks."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from fractions import Fraction as F
from pathlib import Path
from math import lcm, floor, isfinite
from functools import lru_cache
import hashlib
import re
from .speed import level, slide_lead, slide_level, tap_flight, touch_duration

ROOT = Path(__file__).resolve().parent.parent
LEVEL = ["", "Easy", "Basic", "Advanced", "Expert", "Master", "Re:Master", "Utage"]


def num(v):
    return f"{float(v):.3f}".rstrip("0").rstrip(".")


def clock(seconds):
    ms = int(round(max(0., seconds)*1000))
    return f"{ms//60000}:{ms//1000%60:02d}.{ms%1000:03d}"


def expand_ranges(mapping):
    out = {}
    for key,value in mapping.items():
        nums = list(map(int,str(key).split("-")))
        a,b = nums[0],nums[-1]
        if a<1 or a>b or b>50000 or len(nums)>2 or not 0.0625<=float(value)<=4096:
            raise ValueError(f"无效的段落设置 {key}")
        for k in range(a,b+1):
            out[k] = float(value)
    return out


def opening_beats(fields,override,meter):
    """A simai subdivision such as {16} does not describe the time signature."""
    if override is not None:
        if type(override) is not int or not 0<=override<=64:
            raise ValueError("预备拍数应为 0 至 64 的整数")
        return override,"manual"
    value=fields.get("clock_count","").split("||",1)[0].strip()
    match=re.fullmatch(r"\+?0*([0-9]{1,2})",value)
    if match and int(match[1])<=64:
        return int(match[1]),"clock_count"
    if meter is not None and 1<=meter<=64 and float(meter).is_integer():
        return int(meter),"meter"
    return 4,"default"


def ranges(pairs,limit):
    used = set()
    for pair in pairs:
        if (len(pair)!=2 or any(type(v) is not int for v in pair)
                or not 1<=pair[0]<pair[1]<=limit):
            raise ValueError(f"标注编号超出原始起音表 {pair}")
        a,b = pair
        for n in range(a,b+1):
            if n in used:
                raise ValueError(f"标注范围重叠 {pair}")
            used.add(n)
        yield a,b


def quantized(beats):
    """Dyadic, dotted and tuplet labels. Timing never moves to the display grid."""
    if beats <= 0:
        return F(1)
    value = F(beats/4).limit_denominator(1536)
    # A common 384th-grid approximation of a 20th alternates 19 and 20 ticks.
    if value in (F(19,384), F(20,384)):
        return F(1,20)
    return value


@lru_cache(maxsize=4096)
def note_value(fraction):
    if fraction.numerator == 1:
        return str(fraction.denominator), fraction.denominator
    if fraction.numerator == 3 and fraction.denominator%2==0:
        return str(fraction.denominator//2)+".", fraction.denominator//2
    if fraction.numerator == 7 and fraction.denominator%4==0:
        return str(fraction.denominator//4)+"..", fraction.denominator//4
    return f"{fraction.numerator}/{fraction.denominator}", round(float(1/fraction), 3)


@dataclass
class Point:
    time: float
    beat: float
    ids: tuple
    hits: tuple
    small: bool = False
    unit: F = F(1)
    ink: float = 1.
    bar: int = 0
    hidden: bool = False
    hide_label: bool = False

    @property
    def touch(self):
        return any(h.touch for h in self.hits)


def cluster(chart, config):
    pairs = list(ranges(config.get("merge", []),len(chart.events)))
    merge = {n for a,b in pairs for n in range(a+1,b+1)}
    split = set(config.get("split",[])) | {a for a,b in pairs}
    points = []
    for e in chart.events:
        # Only collapse written pseudo-EACH, or near-coincident inputs on a very fine grid.
        auto = (points and (e.pseudo or (e.time-points[-1].time <= .012
                and e.beat-points[-1].beat <= 1/32+1e-7)))
        if e.id in merge or (auto and e.id not in split and config.get("auto_merge",True)):
            p = points[-1]
            p.ids += (e.id,)
            p.hits += e.hits
        else:
            points.append(Point(e.time,e.beat,(e.id,),e.hits))
    return points


def sectors(point):
    """Physical order of peripheral touch and key sensors in 16 half-key steps."""
    found = set()
    for h in point.hits:
        if h.pad[0]=="C" or h.held:
            continue
        slot = 2*(int(h.pad[-1])-1)
        found.add((slot - int(h.pad[0] in "DE"))%16)
    return found


def mark_sweeps(points, config, limit):
    """Track monotonically adjacent moving inputs, including two simultaneous hands."""
    if config.get("auto_sweep",True):
        seats = list(map(sectors,points))
        i = 0
        while i < len(points)-2:
            best = i
            for seat in seats[i]:
                for step in (-2,-1,1,2):
                    j = i
                    previous_dt = 0
                    while j+1 < len(points):
                        dt = points[j+1].time-points[j].time
                        if (dt > .091 or dt<=0 or (previous_dt and not .79<=dt/previous_dt<=1.26)
                            or (seat+(j-i+1)*step)%16 not in seats[j+1]):
                            break
                        previous_dt = dt
                        j += 1
                    best = max(j,best)
            if best-i >= 3 or (best-i==2 and points[best].time-points[i].time<.12):
                # A chord hit at the end of a run often starts a new action.
                if len(points[best].hits)>len(points[best-1].hits) and best-i>=3:
                    best -= 1
                for p in points[i+1:best+1]:
                    p.small = True
                i = best+1
            else:
                i += 1
    for key, hide in [("sweeps", True),("regular", False)]:
        for a,b in ranges(config.get(key,[]),limit):
            for p in points:
                if a <= p.ids[0] <= b:
                    p.small = hide and p.ids[0] != a
    return points


def metadata(chart, custom):
    data = chart.fields
    title = data.get("title","Untitled")
    kind = re.match(r"\[(DX|ST|SD|UTAGE)\]\s*",title,re.I)
    n = chart.difficulty
    info = dict(title=title[kind.end():] if kind else title, artist=data.get("artist") or "—",
                level=data.get(f"lv_{n}") or "—", difficulty=LEVEL[n],
                designer=data.get(f"des_{n}") or data.get("des") or "—",
                cabinet=kind[1].upper() if kind else "SIMAI", genre=data.get("genre") or "—",
                id=data.get("shortid") or "—", base=data.get("wholebpm") or num(chart.tempos[0][2]))
    info.update({k:str(v) for k,v in custom.items() if k in info})
    if info["cabinet"]=="SIMAI" and info["id"].zfill(6)=="011663":
        info["cabinet"]="DX"
    return info


class Timeline:
    """All core methods consume absolute chart seconds, including &first and shift."""
    def __init__(self, chart, settings=None):
        self.source_chart = chart
        self.skin = None
        self.digest = hashlib.sha256(chart.fields[f"inote_{chart.difficulty}"].encode()).hexdigest()
        # A digest identifies the chart in analysis reports. It never supplies settings.
        self.config = cfg = dict(settings or {})
        unknown = set(cfg)-{"metadata","start_beat","segments","intro","outro","meter","grids","clock_count",
                                 "color_scale","auto_sweep","auto_merge","merge","split","sweeps","regular",
                                 "speed","approach","flight","lead_px","tail_bars","stage_alpha",
                                 "note_scale","lane_scale","display_bpm","tap_speed","touch_speed",
                                 "slide_delay","slide_offset","motion","answer_volume","units","pickups","guide_gaps","small","full",
                                 "hide","hide_label","inverse_fraction","ink"}
        if unknown:
            raise ValueError("未知设置 "+str(sorted(unknown)))
        self.motion = "majdata"
        if cfg.get("motion",self.motion)!=self.motion:
            raise ValueError("仅支持 MajdataPlay 动作。请从标注文件中移除旧版 motion 字段。")
        # Some converted charts encode a rest with a temporary BPM. Rebuild
        # only the display grid, preserving all physical timestamps and paths.
        if "display_bpm" in cfg:
            display=float(cfg["display_bpm"])
            if not 1<=display<=10000:
                raise ValueError("显示 BPM 必须在 1 至 10000 之间")
            zero=chart.sec(0)
            chart=replace(chart,tempos=[(zero,0.,display)],
                          events=[replace(e,beat=(e.time-zero)*display/60) for e in chart.events])
        self.chart=chart
        self.info = metadata(chart,cfg.get("metadata",{}))
        self.speed = float(cfg.get("speed",1.))*960
        self.answer_volume = float(cfg.get("answer_volume",1.))
        if not 0<=self.answer_volume<=2:
            raise ValueError("应答拍手音量范围 0 至 2")
        self.tap_speed = level(cfg.get("tap_speed",7.0))
        self.touch_speed = level(cfg.get("touch_speed",7.0),"触摸")
        self.touch_time = touch_duration(self.touch_speed)
        self.slide_delay = slide_level(cfg.get("slide_delay",0))
        self.slide_offset = float(cfg.get("slide_offset",0))
        if not -.5<=self.slide_offset<=.5:
            raise ValueError("滑条显示偏移范围为 -0.5 至 0.5 秒")
        base_flight=tap_flight(self.tap_speed)
        approach=base_flight*(1+1/(.265*3.575))
        self.approach=float(cfg.get("approach",approach))
        self.flight=float(cfg.get("flight",self.approach*.6 if "approach" in cfg else base_flight))
        self.slide_lead=slide_lead(self.approach,self.slide_delay,self.slide_offset)
        self.slide_fade=max(0.,min(.2,self.slide_lead-.05))
        self.lead_px = float(cfg.get("lead_px",0))
        self.manual_motion=any(key in cfg for key in ("approach","flight","lead_px"))
        self.note_scale = float(cfg.get("note_scale",1))
        self.lane_scale = float(cfg.get("lane_scale",1))
        if not .5<=self.note_scale<=1.65 or not .6<=self.lane_scale<=1.4:
            raise ValueError("左侧倍率为 0.5 至 1.65，底栏倍率为 0.6 至 1.4")
        if not .05<=self.flight<self.approach or not 0<=self.lead_px<60:
            raise ValueError("进圈飞行时长需小于显示时长，前置距离不能超过 60 px")
        self.colors = float(cfg.get("color_scale", .5 if chart.tempos[0][2] < 120 else 1.))
        if not 192 <= self.speed <= 3840 or not .12<=self.approach<=3 or not .125<=self.colors<=4:
            raise ValueError("速度、进圈时间或颜色倍率超出范围")
        self.points = mark_sweeps(cluster(chart,cfg),cfg,len(chart.events))
        by_id = {i:p for p in self.points for i in p.ids}
        for key,attr,flag in (("full","small",False),("small","small",True),
                             ("hide","hidden",True),("hide_label","hide_label",True)):
            for item in cfg.get(key,[]):
                first,last=item if isinstance(item,list) else (item,item)
                if not 1<=first<=last<=len(chart.events):
                    raise ValueError(f"{key} 标注超出谱面起音编号")
                for uid in range(first,last+1):
                    setattr(by_id[uid],attr,flag)
        self.inverse_fraction=bool(cfg.get("inverse_fraction",False))
        self.times = [p.time for p in self.points]
        self.guides=[]
        for uid in cfg.get("guide_gaps",[]):
            if not 1<=uid<len(chart.events):
                raise ValueError("空心提示必须放在两个连续起音之间")
            p,q=by_id[uid],by_id[uid+1]
            if p is q:
                raise ValueError("两个合并的起音无法插入空心提示")
            self.guides.append((p.time+q.time)/2)
        self.guides.sort()
        self.bars = [float(cfg.get("start_beat",0))]
        # A manually chosen first bar may land exactly on the first hit. Playback,
        # seeking and cuts must still include the track before that bar.
        self.segment_origin = chart.sec(self.bars[0])
        self.origin = min(0., self.segment_origin)
        if self.segment_origin>self.times[0]+1e-7:
            raise ValueError("起始拍晚于第一颗音符")
        # A meter record spans between two strong barlines and can cover odd meters.
        meter = expand_ranges(cfg.get("meter",{}))
        self.clock_count,self.clock_source=opening_beats(
            chart.fields,cfg.get("clock_count"),meter.get(1) if self.bars[0]==0 else None)
        # A headless slide can precede the first tap. Ignore display-only BPM
        # overrides and the song's summary BPM when timing the opening clicks.
        self.first_note=min(chart.times[0],chart.slides[0].head) if chart.slides else chart.times[0]
        self.clock_bpm=self.source_chart.tempos[self.source_chart.tempo_index(self.first_note)][2]
        self.clock_times=()
        self.pre_roll=0.
        count = int(cfg.get("segments",0))
        last = max(chart.beat(chart.last_sound), chart.beat(chart.end))
        if not 0<=count<=50000 or last>200000 or not isfinite(self.segment_origin):
            raise ValueError("无效谱长")
        tail = int(cfg.get("tail_bars",1))
        if not 0<=tail<=64:
            raise ValueError("尾部空段数需为 0 至 64")
        while (len(self.bars)<=count if count else self.bars[-1]<last-1e-8):
            if len(self.bars)>50000:
                raise ValueError("谱面超出 50000 段")
            self.bars.append(self.bars[-1]+meter.get(len(self.bars),4))
        if not count:
            for _ in range(tail):
                self.bars.append(self.bars[-1]+4.)
        self.bar_times = [chart.sec(b) for b in self.bars]
        self.total = len(self.bars)-1
        if self.bar_times[-1]<=self.times[-1]:
            raise ValueError("指定的段数无法覆盖全部起音")
        self.end = self.bar_times[-1]
        # An optional user intro is measured back from segment one.
        # Do not insert any lead-in for an ordinary track.
        segment_intro = float(cfg.get("intro",0.))
        self.outro = float(cfg.get("outro",0.))
        if not 0<=segment_intro<=3600 or not 0<=self.outro<=3600:
            raise ValueError("无效的片头片尾时间")
        self.film_start = min(self.origin,self.segment_origin-segment_intro)
        self.intro = self.origin-self.film_start
        self.film_end = max(self.end+self.outro,chart.last_sound+.2)
        self.timecodes = []
        for mark in sorted(self.bar_times+self.times+self.guides):
            if not self.timecodes or mark-self.timecodes[-1]>1e-7:
                self.timecodes.append(mark)
        self.grid = []
        overrides = expand_ranges(cfg.get("grids",{}))
        if any(k>self.total for k in set(overrides)|set(meter)):
            raise ValueError("小节设置超出谱面长度")
        self.ticks = []
        for n,(start,end) in enumerate(zip(self.bars,self.bars[1:]),1):
            i = bisect_left(self.times,chart.sec(start)-1e-8)
            j = bisect_left(self.times,chart.sec(end)-1e-8)
            grid = 1
            for k in range(i,j):
                p = self.points[k]
                p.bar = n
                step = min(end,self.points[k+1].beat if k+1<len(self.points) else end)-p.beat
                p.unit = quantized(step)
                grid = lcm(grid,F((p.beat-start)/4).limit_denominator(384).denominator)
                if grid > 1536:
                    grid = 1536
            self.grid.append(int(overrides.get(n,grid)))
            # The video subdivides the bar in screen time even if the score
            # changes BPM inside it. Notes keep their true audio timestamps.
            bar_seconds=self.bar_times[n]-self.bar_times[n-1]
            k = 0
            while start+k*.25<end-1e-8:
                seconds=self.bar_times[n-1]+bar_seconds*k*.25/(end-start)
                self.ticks.append((seconds,2 if not k else 1 if k%4==0 else 0))
                k+=1
        self.tick_times = [x[0] for x in self.ticks]
        custom_ink={int(key):float(value) for key,value in cfg.get("ink",{}).items()}
        for k,p in enumerate(self.points):
            before = quantized(p.beat-self.points[k-1].beat) if k else p.unit
            # A rest after the barline belongs to the new bar. It must not
            # darken the final offbeat or change the previous note's label.
            p.ink = custom_ink.get(p.ids[0],note_value(min(before,p.unit,F(1)))[1]*self.colors)
        units={}
        for uid,v in cfg.get("units",{}).items():
            unit=F(str(v))
            if not 0<unit<=64 or int(uid) not in by_id:
                raise ValueError("无效的手工分音标注")
            p=by_id[int(uid)]
            p.unit=unit
            units[round(p.time,7)]=unit
        pickups={round(self.bar_times[n-1],7) for n in cfg.get("pickups",[]) if 1<=n<=self.total}
        self.segments = []
        for start,end in zip(self.timecodes,self.timecodes[1:]):
            prev = bisect_right(self.times,start+1e-7)-1
            if self.segments and prev>=0 and start-self.times[prev]>1e-7 and round(start,7) not in pickups:
                # Empty bars do not introduce a fresh stroke or reset the speed.
                self.segments.append(self.segments[-1])
                continue
            beats = chart.beat(end)-chart.beat(start)
            unit = units.get(round(start,7),quantized(beats))
            # Normalize the rounded 20ths for the readout only, preserving all onsets.
            eq = 15/(end-start)
            if unit == F(1,20) or round(start,7) in units:
                eq = chart.tempos[chart.tempo_index(start)][2]/(16*float(unit))
            self.segments.append((unit,eq))

    def enable_clock(self,policy):
        """Place a complete count-in without moving the track or any notes."""
        count=self.clock_count
        if not count or policy=="off":
            return
        beat=60/self.clock_bpm
        length=count*beat
        if not 0<length<=3600:
            raise ValueError("预备拍总时长无效，请检查开头 BPM 和拍数")
        # MajdataPlay starts at music zero when a complete count fits.
        # A chart starting before the recording needs the lead-in even earlier.
        if policy=="before" or self.first_note+1e-8<length:
            self.pre_roll=length
            self.clock_times=tuple(self.origin-i*beat for i in range(count,0,-1))
            self.film_start=min(self.film_start,self.clock_times[0])
            self.intro=self.origin-self.film_start
        else:
            self.clock_times=tuple(i*beat for i in range(count))

    def include_track(self,seconds):
        """Use the recording for transport length without moving a single beat."""
        if {"tail_bars","segments","outro"}.intersection(self.config):
            # Explicit chart bounds remain meaningful for analysis and clips.
            self.film_end=max(self.film_end,seconds)
        else:
            # The rounded final grid bar is not a reason to pad or cut audio.
            # Allow a short release only for hits beyond the recorded ending.
            self.end=self.film_end=max(seconds,self.chart.last_sound+.2)

    def segment(self,t):
        if t < self.segment_origin:
            return 0,0,1
        i = min(self.total-1, bisect_right(self.bar_times,t)-1)
        pos = (self.chart.beat(t)-self.bars[i])/max(4.,self.bars[i+1]-self.bars[i])
        return i+1, min(self.grid[i],1+floor(max(0,pos)*self.grid[i]+1e-9)), self.grid[i]

    def current(self,t):
        if t<self.times[0]:
            t = self.times[0]
        j = min(len(self.segments)-1,bisect_right(self.timecodes,t+1e-9)-1)
        return self.segments[j]

    def lane_x(self,onset,now):
        return 300 + (onset-now)*self.speed
