"""Rhythm analysis layout, with live chart geometry."""
import math
from dataclasses import replace
from bisect import bisect_left, bisect_right


from .draw import Drawing, BLACK, WHITE, LIGHT, PANEL, rect, clamp, cover_image
from .stage import CX, CY, Stage
from .timing import clock, num, note_value
from .notes import HEADS, category
from .summary import EndCard, OpeningCard

HUES = {.5:0x132754, 1:0x132754, 2:0x132754, 3:0x165934, 4:0x1742b4, 5:0x9161cd, 6:0x147340,
        7:0xda618d, 8:0xeb3722, 10:0x9854dc, 12:0xff7c1a, 14:0xf17191, 16:0x3183fb,
        20:0xc691ff, 24:0x15af5d, 28:0xe884ca, 32:0x8fc4ff, 40:0xe39aff,
        48:0x7ee1ab, 64:0xcdd9ff, 96:0xebfff9}
ACCENT = [0x582386,0x3b7bb2,0x26995d,0xb6890b,0xc13b4d,0x582386,0xb975c2,0xac4d93]
BAR = [0x381364,0x215678,0x145b39,0x795800,0x901c38,0x381364,0x6b4480,0x863271]
UPS, DOWNS = 0xff574d,0x26b174

# Rhythm layout, in 1920 x 1080 design coordinates. Keep the Majdata
# simulation in its native space, including note travel and hit effects.
DISC_X, DISC_Y, DISC_ZOOM = 420, 432, 1.30
PANEL_X = 1416
STATS_LEFT, STATS_RIGHT = 864, PANEL_X-36


def inset_bounds(height):
    """Same even-sized square for the live, still and FFmpeg compositors."""
    scale = height/1080
    # YUV 4:2:0 snaps the overlay origin to even coordinates.
    half = 2*round(285*DISC_ZOOM*scale/2)
    return round(DISC_X*scale)-half, round(DISC_Y*scale)-half, 2*half


def ink(value):
    if abs(value-8)<.2:return HUES[8]
    return HUES.get(value,0x777d8c)


def rate(t):
    return f"{round(t,6):.1f}"


def outer(p):
    if any(h.brk for h in p.hits):
        return 0xff721f,6.5
    if len(p.hits)>1:
        return 0xffdb60,3
    if p.hits[0].star:
        return 0x209eff,3
    return WHITE,2.8


def gem(g,x,y,r,hue,edge,w):
    coords = [(x,y-r),(x+r,y),(x,y+r),(x-r,y)]
    g.poly(coords,hue)
    g.poly(coords,edge,w)


def tuplet(value):
    v = int(value)
    if v!=value or v<3:
        return ""
    while v%2==0:
        v//=2
    return str(v) if 1<v<20 else ""


def rhythm_note(g,p,x,y,display_label=True,scale=1.):
    if p.hidden:return
    edge,w = outer(p)
    hue = ink(p.ink)
    r = (15.6 if p.small else 34.)*scale
    if p.small:
        w = min(w,3.) if w<=4 else 5.5
    if any(h.fire for h in p.hits):
        for k in range(16,0,-1):
            g.circle(x,y,scale*(19+4.6*k),0xffbf00,0,.009*(17-k))
    ex = any(h.ex for h in p.hits)
    if p.touch:
        gem(g,x,y,r,BLACK,edge,w*1.08)
        gem(g,x,y,max(3,r-w*.85-2),hue,hue,1)
    else:
        g.circle(x,y,r,BLACK)
        if w>4:
            g.circle(x,y,r+1.5,edge)
        g.circle(x,y,r-(w if w>4 else w/2+2.2),hue)
        if ex:
            n=14 if p.small else 30
            for k in range(n):
                a = k*2*math.pi/n
                g.circle(x+r*math.cos(a),y+r*math.sin(a),max(1.5,w*.5),edge)
        elif w<=4:
            g.circle(x,y,r,edge,w)
    mark = tuplet(p.unit.denominator)
    if mark and not p.small:
        g.text(x,y+10*scale,mark,31*scale,WHITE,"center",38*scale)
    if not p.small and not p.hide_label and display_label:
        label = note_value(p.unit)[0]
        g.text(x+.14,1069.78,label,27.65,BLACK,"center",limit=54)


class Film:
    def __init__(self, timeline, height=1080, artwork=None, external=False, note_rate=1.):
        self.tl = tl = timeline
        self.g = g = Drawing(height)
        self.stage = None if external else Stage(tl,note_rate)
        self.n = tl.chart.difficulty
        self.counts = tl.chart.count()
        self.card=EndCard(tl,self.counts)
        art = cover_image(artwork)
        self.opening=OpeningCard(tl,art if self.stage else None)
        if self.stage:
            self.place_stage()
            self.stage.base(g,art)
            g.c.restore()
        self.fixed_panel(art)
        self.backdrop = g.data.copy()

    def place_stage(self):
        c = self.g.c
        c.save()
        c.translate(DISC_X, DISC_Y)
        c.scale(DISC_ZOOM, DISC_ZOOM)
        c.translate(-CX, -CY)

    def fixed_panel(self,art):
        g, tl = self.g,self.tl
        m = tl.info
        width = 1920-PANEL_X
        center = PANEL_X+width/2
        left, right = PANEL_X+32, center+14
        text_width = width-64
        column_width = 1920-32-right
        g.fill(PANEL_X,0,width,880,PANEL)
        if art:
            g.image(art,center-150,42,300,300)
        else:
            # Unique per-chart cover from its own density profile.
            g.fill(center-150,42,300,300,0x241a33)
            for k in range(112):
                a = 2*math.pi*k/112
                begin = int(k*len(tl.points)/112)
                stop = min(len(tl.points),max(begin+1,int((k+1)*len(tl.points)/112)))
                val = tl.points[begin]
                d = tl.points[stop-1].time-val.time
                length = max(6,min(88,4.5*(stop-begin)/max(.1,d)))
                g.line(center+49*math.cos(a),192+49*math.sin(a),
                       center+(49+length)*math.cos(a),192+(49+length)*math.sin(a),ink(val.ink),3)
            g.text(center,203,m["id"],26,WHITE,"center",86)
        for x,y,label in [(left,397,"TITLE"),(left,482,"ARTIST"),(left,564,"BASE BPM"),
                          (right,564,"ID"),(left,644,"GENRE"),(right,644,"CABINET")]:
            g.text(x,y,label,22,LIGHT)
        g.text(left,436,m["title"],34,limit=text_width)
        g.text(left,521,m["artist"],28,limit=text_width)
        for x,y,key in [(left,597,"base"),(right,597,"id"),(left,677,"genre"),(right,677,"cabinet")]:
            g.text(x,y,m[key],30,limit=column_width)
        g.fill(PANEL_X,764,width,116,ACCENT[self.n])
        g.text(left,809,m["difficulty"],22,limit=136)
        g.text(left+152,809,"NOTES DESIGNER",22)
        g.text(left,848,m["level"],30,limit=136)
        g.text(left+152,848,m["designer"],28,limit=text_width-152)
        for x,y,label,align in [(STATS_LEFT,444,"SEGMENT","left"),(STATS_RIGHT,444,"TOTAL","right"),
              (STATS_LEFT,564,"16TH EQUIV","left"),(STATS_RIGHT,564,"BPM","right"),
              (STATS_LEFT,712,"NEXT BPM CHANGE","left")]:
            g.text(x,y-1,label,20,LIGHT,align)
        g.text(STATS_RIGHT,500,tl.total,50,WHITE,"right")
        for y in (602,614):
            g.fill(STATS_LEFT+120,y,22,4,WHITE)
        self.badge(STATS_LEFT+220,16,"16")
        g.fill(0,840,PANEL_X,40,PANEL)
        g.fill(0,1040,1920,40,WHITE)
        g.fill(0,880,1920,160,BLACK)
        for i,(t,b,bpm) in enumerate(tl.chart.tempos):
            if i and tl.origin<=t<=tl.end:
                x=PANEL_X*(t-tl.origin)/(tl.end-tl.origin)
                g.poly([(x-7,830),(x+7,830),(x,840)], UPS if bpm>tl.chart.tempos[i-1][2] else DOWNS)

    def badge(self,x,value,caption):
        g=self.g
        g.circle(x,606,26.3,WHITE)
        g.circle(x,606,23.4,BLACK)
        g.circle(x,606,21.8,ink(value))
        mark=tuplet(value)
        if mark:g.text(x,614,mark,25,WHITE,"center")
        g.text(x,654,caption,25,WHITE,"center",limit=110)

    def info(self,t):
        g,tl = self.g,self.tl
        seg,pos,d = tl.segment(t)
        right = g.text(STATS_LEFT,500,seg,50)
        if seg and t<tl.end:
            g.text(right+12,487,f"{pos}/{d}",31,limit=220)
        frac,eq=tl.current(t)
        numer,denom=frac.numerator,frac.denominator
        caption=f"{denom}/{numer}" if tl.inverse_fraction else f"{numer}/{denom}"
        self.badge(STATS_LEFT+42,denom*tl.colors,caption)
        g.text(STATS_LEFT+276,630,"in",50)
        g.text(STATS_RIGHT,630,rate(eq),50,WHITE,"right",157)
        c=tl.chart
        index=c.tempo_index(t)
        base,_,bpm=c.tempos[index]
        if index+1<len(c.tempos):
            when,_,new=c.tempos[index+1]
            remain = max(0.,when-t)
            dest = UPS if new>bpm else DOWNS
            x=g.text(STATS_LEFT,767,num(bpm),50,limit=112)+19
            g.line(x,752,x+21,752,WHITE,3.7)
            g.line(x+12,742,x+22,752,WHITE,3.7)
            g.line(x+12,762,x+22,752,WHITE,3.7)
            g.text(x+41,767,num(new),50,dest,limit=112)
            g.text(STATS_RIGHT-31,767,rate(remain),50,WHITE,"right",178)
            g.text(STATS_RIGHT-1,767,"s",49,WHITE,"right")
        else:
            g.text(STATS_LEFT,758,"--",50)
            g.text(STATS_RIGHT-31,763,"--.-",50,WHITE,"right")
            g.text(STATS_RIGHT-1,763,"s",48,WHITE,"right")
        elapsed = max(0,min(t,tl.end)-tl.origin)
        g.fill(0,840,PANEL_X*elapsed/(tl.end-tl.origin),40,BAR[self.n])
        g.text(23,868,clock(elapsed)+" / "+clock(tl.end-tl.origin),25)
        return index,bpm

    def lane(self,t,index,bpm):
        g,tl = self.g,self.tl
        c=tl.chart
        lo,hi=t-95/tl.speed,t+1710/tl.speed
        g.c.save()
        g.c.clipRect(rect(185,880,1735,200))
        i=bisect_left(tl.tick_times,lo)
        j=bisect_right(tl.tick_times,hi)
        for seconds,weight in tl.ticks[i:j]:
            x=tl.lane_x(seconds,t)
            if weight:
                extent,w = (55,6) if weight==2 else (45,1.8)
                g.fill(x-w/2,960-extent,w,extent*2,WHITE)
            else:
                g.circle(x,960,2.15,WHITE)
        for moment in tl.guides[bisect_left(tl.guides,lo):bisect_right(tl.guides,hi)]:
            x=tl.lane_x(moment,t)
            for j in range(12):
                theta=math.pi*j/6
                g.circle(x+15.5*tl.lane_scale*math.cos(theta),960+15.5*tl.lane_scale*math.sin(theta),
                         1.6*tl.lane_scale,WHITE,0,clamp((x-225)/64))
        a,b=bisect_left(tl.times,lo),bisect_right(tl.times,hi)
        hidden=self.stage.hidden & HEADS if self.stage else 0
        # The note centers stay on the exact clock, including overlapping 24ths.
        for k in range(a,b):
            p=tl.points[k]
            if hidden:
                hits=tuple(h for h in p.hits if not hidden & category(h))
                if not hits:continue
                if len(hits)!=len(p.hits):p=replace(p,hits=hits)
            x=tl.lane_x(p.time,t)
            alpha=clamp((x-225)/64)
            if not alpha:
                continue
            if alpha<1:
                g.c.saveLayerAlpha(rect(175,880,220,200),round(alpha*255))
            rhythm_note(g,p,x,960,scale=tl.lane_scale)
            if alpha<1:
                g.c.restore()
        g.c.restore()
        g.circle(300,960,max(44,41*tl.lane_scale),WHITE,2.8)
        shape=[(0,880),(202,880),(233,980),(202,1080),(0,1080)]
        g.poly(shape,PANEL)
        if index and 0<=t-c.changes[index]<.4:
            old=c.tempos[index-1][2]
            g.poly(shape,UPS if bpm>old else DOWNS,0,1-(t-c.changes[index])/.4)
        g.poly([(179,886),(195,886),(225,980),(195,1074),(179,1074),(209,980)],WHITE)
        g.text(100,963,"BPM",23,WHITE,"center")
        g.text(100,1011,num(bpm),56,WHITE,"center",168)

    def frame(self,t):
        """Returns a reusable RGBA buffer; copy if keeping more than one frame."""
        g=self.g
        g.data[:]=self.backdrop
        alpha=self.card.opacity(t)
        if self.stage:
            self.place_stage()
            self.stage.compose(g,t,self.opening,self.card,alpha,supersample=True)
            g.c.restore()
        score_alpha=alpha or self.opening.opacity(t)
        if score_alpha:self.card.scores(g,score_alpha,STATS_LEFT,97,STATS_RIGHT-STATS_LEFT)
        index,bpm=self.info(t)
        self.lane(t,index,bpm)
        return g.data
