"""Large circular confirmation view and a synchronized per-type time strip."""
from bisect import bisect_left, bisect_right
import skia as sk
from .draw import Drawing, WHITE, cover_image, clamp, rect, paint
from .timing import clock, num
from .stage import CX, CY, Stage
from .notes import TAP, HOLD, TOUCH, SLIDE, BREAK, category
from .summary import EndCard, OpeningCard

LABELS=("TAP","HOLD","TOUCH","SLIDE","BREAK")
TYPES=(TAP,HOLD,TOUCH,SLIDE,BREAK)
COLORS=(0xff549c,0xffb5d9,0x52abff,0x23f3dc,0xff8732)
MUTED=0xa9afc0
SPEED=263.
NOW=1342
LEFT=1258
RIGHT=1846


class FocusFilm:
    def __init__(self, timeline, height, artwork, external=False, note_rate=1.):
        if external:
            raise ValueError("「谱面近景」不支持外部谱面确认视频，请切换到「节奏解析」。")
        self.tl=t=timeline
        self.g=g=Drawing(height)
        self.stage=Stage(t,note_rate)
        self.n=t.chart.difficulty
        self.counts=t.chart.count()
        self.card=EndCard(t,self.counts)
        self.lines=[[] for _ in LABELS]
        for e in t.chart.events:
            for h in e.hits:
                i=TYPES.index(category(h))
                self.lines[i].append((e.time,e.time+h.length,h.ex))
        for s in t.chart.slides:
            self.lines[4 if s.brk else 3].append((s.head+s.wait,s.end,False))
        self.start=[]
        self.longest=[]
        for parts in self.lines:
            parts.sort()
            self.start.append([a for a,b,x in parts])
            self.longest.append(max([b-a for a,b,x in parts]+[0.]))
        art=cover_image(artwork)
        self.opening=OpeningCard(t,art)
        g.c.clear(0xff090b12)
        c=sk.GradientShader.MakeLinear([(0,0),(1920,950)],[0xff131728,0xff080a11,0xff101421])
        g.c.drawRect(rect(0,0,1920,1080),sk.Paint(Shader=c))
        g.c.save()
        self.place()
        self.stage.base(g,art)
        g.c.restore()
        g.fill(1076,77,1.5,928,0x2d3447)
        if art:
            g.image(art,1140,80,242,242)
        else:
            g.fill(1140,80,242,242,0x2b2444)
            g.text(1261,218,"SIMAI",42,0xe9dfff,"center")
        m=t.info
        g.text(1432,116,m.get("difficulty","MASTER").upper()+"   "+m["level"],30,0xd1acff,limit=420)
        g.text(1432,183,"BPM",23,MUTED)
        g.text(1432,253,"TAP SPEED",23,MUTED)
        g.text(1432,317,"TOUCH SPEED",23,MUTED)
        g.text(RIGHT,254,f"{t.tap_speed:.2f}",42,WHITE,"right")
        g.text(RIGHT,318,f"{t.touch_speed:.2f}",42,WHITE,"right")
        g.text(1138,409,m["title"],54,WHITE,limit=714)
        g.text(1141,458,m["artist"],28,MUTED,limit=710)
        g.fill(1140,502,RIGHT-1140,1,0x323746)
        for i,(label,color) in enumerate(zip(LABELS,COLORS)):
            y=600+67*i
            g.text(1140,y+8,label,25,color)
            g.fill(LEFT,y-1,RIGHT-LEFT,2,0x303644)
        g.text(NOW,550,"NOW",18,0xffebbb,"center")
        g.text(RIGHT,550,"+1.9 s",18,MUTED,"right")
        g.fill(NOW-1,565,2,339,0xffecbf,.87)
        g.fill(1140,949,RIGHT-1140,4,0x343844)
        g.text(RIGHT,1001,clock(t.end-t.origin),25,MUTED,"right")
        self.backdrop=g.data.copy()

    def place(self):
        self.g.c.translate(536,547)
        self.g.c.scale(2,2)
        self.g.c.translate(-CX,-CY)

    def frame(self,t):
        g=self.g
        g.data[:]=self.backdrop
        g.c.save()
        self.place()
        card_alpha=self.card.opacity(t)
        self.stage.compose(g,t,self.opening,self.card,card_alpha,supersample=False)
        g.c.restore()
        tl=self.tl
        tempo=tl.chart.tempos[tl.chart.tempo_index(t)][2]
        g.text(RIGHT,184,num(tempo),42,WHITE,"right",270)
        opening_alpha=self.opening.opacity(t)
        if opening_alpha:
            self.card.scores(g,opening_alpha,1132,72,722,replace_panel=True)
        g.c.save()
        g.c.clipRect(rect(LEFT-1,564,RIGHT-LEFT+2,345))
        for i,parts in enumerate(self.lines):
            if self.stage.hidden & TYPES[i]:continue
            color=COLORS[i]
            y=600+67*i
            start=bisect_left(self.start[i],t-self.longest[i]-.44)
            end=bisect_right(self.start[i],t+2.04)
            visible=set()
            for a,b,ex in parts[start:end]:
                if a==b and a in visible:
                    continue
                visible.add(a)
                x=NOW+(a-t)*SPEED
                z=NOW+(b-t)*SPEED
                glow=clamp(1-max(0,t-b)/.125) if t>=a else 0
                alpha=clamp(.22+.78*(z-LEFT)/(NOW-LEFT))
                if b>a:
                    g.line(x,y,z,y,color,12,.48*alpha)
                    g.circle(z,y,7,color,alpha=alpha)
                if glow:
                    g.circle(NOW,y,21,color,alpha=.19*glow)
                    g.circle(NOW,y,15,color,alpha=.44*glow)
                    g.circle(NOW,y,7,WHITE,alpha=glow)
                g.circle(x,y,10,0x090c18)
                g.circle(x,y,8,color,3.6,alpha)
                if ex:
                    g.circle(x,y,3.4,WHITE,alpha=alpha)
        g.c.restore()
        if card_alpha:
            g.fill(1110,522,770,405,0x0A0C14,card_alpha)
            self.card.scores(g,card_alpha,1168,591,636)
        elapsed=t-tl.origin
        g.fill(1140,949,(RIGHT-1140)*clamp(elapsed/(tl.end-tl.origin)),4,0x8ceada)
        g.text(1140,1001,clock(max(0,elapsed)),25)
        return g.data
