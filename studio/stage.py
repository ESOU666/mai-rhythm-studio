"""Composite MajdataPlay poses and the supplied PNG skin into a film."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from copy import copy
from math import pi, hypot
import skia as sk

from . import skin
from .wardrobe import default_skin, missing
from .geometry import button, sensor
from .majdata import backend, Buffer, SlidePath, sensor_id, metrics
from .draw import WHITE, rect, clamp, paint, SAMPLING

CX, CY, R = 340, 440, 213
U = R/4.8
TAP_RADIUS = 122*U/200
INNER = 1.225/4.8


def xy(z):
    return CX+R*z.real, CY+R*z.imag


def world(x,y):
    return CX+U*x, CY-U*y


def arc(g,r,start,sweep,color,alpha,width):
    if alpha>0 and r>0:
        g.c.drawArc(rect(CX-r,CY-r,2*r,2*r),start,sweep,False,
                    paint(color,width,round(clamp(alpha)*255)))


def style(brk, each):
    return "_break" if brk else "_each" if each else ""


# Local positions and mirrored X from MajdataPlay's Slide_Wifi scene layout.
WIFI_POSITIONS=((1.578,3.894),(1.389,3.392),(1.1561913,2.811),(.911,2.204),
                (.641,1.597),(.329,.841),(.017,.113),(-.28,-.61),(-.577,-1.321),
                (-.864,-2.05),(-1.225,-2.868))


def fan(path):
    rot=(path.source.legs[0].start-1)*pi/4
    from cmath import rect as polar
    v=polar(U,rot)
    return tuple((CX+p.real,CY+p.imag,rot*180/pi) for p in
                 (complex(x,-y)*v for x,y in WIFI_POSITIONS))


class Stage:
    def __init__(self,timeline):
        self.tl=tl=timeline
        self.chart=c=tl.chart
        selected=tl.skin or default_skin()
        if selected is None:
            raise ValueError("缺少谱面皮肤，请选择包含 TapSkins 的皮肤目录或 ZIP（--skin），"
                             "也可放入曲库的 Skins/skin。")
        issues=missing(tl)
        if issues:
            raise ValueError("皮肤缺少谱面所需的图案 "+", ".join(issues))
        self.images=selected.images
        self.guide_bounds={name:skin.guide_masks(image,22.5 if name.startswith("arc") else 0) for name,image in self.images.items()
                           if name.startswith(("arc","each_line_"))}
        self.layer=None
        self.lib=backend()
        self.speed,self.touch_time,self.rate,_,_=metrics(tl.tap_speed,tl.touch_speed)
        self.travel=tl.approach
        self.offset=tl.slide_offset
        if tl.manual_motion:
            self.speed=3.575/tl.flight
            self.rate=1/(self.speed*(tl.approach-tl.flight))
            self.offset=3.926913/self.speed-tl.slide_lead
        self.slider=[]
        self.sstarts=[s.head for s in c.slides]
        self.branches=defaultdict(list)
        self.longest=max([s.duration+s.wait for s in c.slides]+[0])
        counts=Counter(self.sstarts)
        for s in c.slides:
            path=SlidePath(s)
            info=style(s.brk,counts[s.head]>1)
            self.branches[s.head,s.legs[0].start].append(path)
            bars=fan(path) if path.wifi else [(CX+U*x,CY-U*y,-rot) for x,y,rot,_ in path.arrows]
            self.slider.append((path,info,bars))
        self.total=c.count()["total"]
        self.completions=sorted([e.time+h.length for e in c.events for h in e.hits]+[s.end for s in c.slides])
        self.positions={}
        for e in c.events:
            for h in e.hits:
                if h.pad not in self.positions:
                    self.positions[h.pad]=xy(sensor(h.pad))
        self.hold_window=max([h.length for _,h in c.holds]+[0])
        self.scale=timeline.note_scale

    def _time(self,age):
        if not self.tl.lead_px or age>=0:
            return age
        # Only an explicit lead_px in local settings alters the motion.
        f=self.tl.flight
        weight=clamp(-age/min(.036,f*.16))-clamp(-age/f)
        return age-self.tl.lead_px*weight/(U*self.speed)

    def state(self,remaining):
        if remaining<=0:
            return 1.,1.
        b=Buffer()
        self.lib.mp_tap(1,self._time(-remaining),self.speed,self.rate,0,0,b)
        return b[2], (max(INNER,hypot(b[0],b[1])/4.8) if b[2]>0 else INNER)

    def base(self,g,cover):
        g.skin_images=self.images
        g.c.save()
        g.c.clipPath(sk.Path().addCircle(CX,CY,R+24),True)
        g.circle(CX,CY,R+25,0x10101a)
        if cover:
            g.image(cover,CX-238,CY-238,476,476,float(self.tl.config.get("stage_alpha",.23)))
        shade=sk.GradientShader.MakeRadial((CX,CY),R+24,
                    [0x12000413,0x33020510,0x80050616,0xe3040610],[0,.69,.91,1])
        g.c.drawCircle(CX,CY,R+24,sk.Paint(Shader=shade,AntiAlias=True))
        g.c.restore()
        if "outline" in self.images:
            skin.draw(g,"outline",CX,CY,U)
            arc(g,R+14,-108,36,0x423c53,1,7)
            return
        g.circle(CX,CY,R+13,0x7a84a0,1,.42)
        g.circle(CX,CY,R,0x000419,6,.9)
        g.circle(CX,CY,R,0xf9fbff,2.9)
        for k in range(1,9):
            x,y=xy(button(k))
            g.circle(x,y,7.6,0x10142b)
            g.circle(x,y,5.9,WHITE)
            g.circle(x,y,2.0,0x869abb)
            arc(g,R+13,(k-1)*45-72.5,10,0xb5ccdf,.76,2.6)
        arc(g,R+14,-108,36,0x423c53,1,7)

    def slides(self,g,t):
        travelers=[]
        lo=bisect_left(self.sstarts,t-self.longest-.16)
        hi=bisect_right(self.sstarts,t+max(0,self.tl.slide_lead))
        size=self.scale
        for path,suffix,bars in reversed(self.slider[lo:hi]):
            s=path.source
            if t>=s.end-1e-9:
                if s.brk and t<s.end+.15:
                    skin.contact(g,*xy(button(s.legs[-1].end)),t-s.end,size,True)
                continue
            age=t-s.head
            if abs(age)<1e-9: age=0.
            b=path.frame(age,self.speed,self.offset)
            opacity=clamp(b[0])
            first=int(b[1])
            if opacity>0:
                if path.wifi:
                    for idx,(x,y,angle) in enumerate(bars[first:],first):
                        skin.draw(g,f"wifi{suffix}_{idx}",x,y,U*size,angle,opacity,flip=True)
                else:
                    for x,y,angle in reversed(bars[first:]):
                        skin.draw(g,"slide"+suffix,x,y,U*size,angle,opacity)
            if b[2] and b[3] and (s.star or age>=s.wait):
                count=1 if age<=s.wait else int(b[2])
                for i in range(count):
                    j=5+i*3
                    x,y=world(b[j],b[j+1])
                    angle=22.5*(8+i+2*(s.legs[0].start-1)) if path.wifi else -b[j+2]
                    travelers.append((x,y,b[4]*U*size,angle,suffix,b[3]))
        for x,y,width,angle,suffix,alpha in travelers:
            skin.head(g,x,y,width,angle,suffix,True,alpha=alpha)

    def render(self,g,t):
        # Two samples per axis. Downsample only the moving circular layer,
        # leaving the lower lane, typography and song art at source resolution.
        side=round(600*g.c.getTotalMatrix().getScaleX())*2
        if side<=0:
            return
        if self.layer is None or self.layer.width()!=side:
            self.layer=sk.Surface(side,side)
        screen=copy(g)
        screen.skin_images=self.images
        screen.c=c=self.layer.getCanvas()
        c.clear(0)
        c.save()
        c.scale(side/600,side/600)
        c.translate(300-CX,300-CY)
        self.render_notes(screen,t)
        c.restore()
        g.c.drawImageRect(self.layer.makeImageSnapshot(),rect(CX-300,CY-300,600,600),SAMPLING)

    def render_notes(self,g,t):
        g.skin_images=self.images
        count=bisect_right(self.completions,t+1e-9)
        if count:
            arc(g,R+14,-108,36*count/max(1,self.total),skin.CYAN,1,6)
        g.text(CX,193,f"{count:04} / {self.total:04}",16,0xbbc1d0,"center")
        self.slides(g,t)
        c=self.chart
        lo=bisect_left(c.times,t-self.hold_window-.50)
        hi=bisect_right(c.times,t+max(self.travel,self.touch_time))
        scale=self.scale
        heads=[]
        touches=[]
        stack=Counter()
        effects=[]
        for e in reversed(c.events[lo:hi]):
            age=t-e.time
            if -1e-9<age<0:
                age=0.
            each=len(e.hits)>1
            pads=[]
            distance=None
            for h in e.hits:
                end_age=age-h.length
                if abs(end_age)<1e-9: end_age=0.
                pos=self.positions[h.pad]
                if h.fire and 0<=end_age<.49:
                    skin.firework(g,*pos,end_age)
                if 0<=age<.165:
                    effects.append((*pos,age,h.brk,h.touch))
                if h.length and 0<=end_age<.165:
                    effects.append((*pos,end_age,False,h.touch))
                if end_age>=0:
                    continue
                suffix=style(h.brk,each)
                if h.touch:
                    if age<=-self.touch_time:
                        continue
                    sid=sensor_id(h.pad)
                    b=Buffer()
                    self.lib.mp_touch(sid,age,h.length,self.tl.touch_speed,b)
                    if b[3]:
                        stack[sid]+=1
                        touches.append((sid,pos,b,suffix,bool(h.length)))
                    continue
                if age<=-self.travel:
                    continue
                pad=int(h.pad)
                angle=22.5+45*(pad-1)
                b=Buffer()
                options=self.branches.get((e.time,pad),()) if h.star else ()
                if h.length:
                    self.lib.mp_hold(pad,self._time(age),h.length,self.speed,self.rate,b)
                else:
                    spin=options[0].rotation if options else (-180. if "$$" in h.code else 0.)
                    self.lib.mp_tap(pad,self._time(age),self.speed,self.rate,spin,
                                    max(0.,age+self.travel),b)
                if b[2]<=0.005:
                    continue
                if b[4]>0 and age<0:
                    hue=skin.BLUE if h.star and not suffix else skin.TINT[suffix]
                    key="arc_star" if h.star and not suffix else "arc"+suffix
                    if key in self.images:
                        skin.guide(g,key,CX,CY,U*b[4],angle,self.guide_bounds[key],alpha=b[2])
                    else:
                        arc(g,R*b[4],angle-124,68,hue,.39*b[2],1.55)
                    pads.append(pad)
                    distance=b[5]
                heads.append((h,b,age,angle,suffix,len(options)>1))
            if len(pads)>=2:
                ratio=self.lib.mp_each(distance,self.rate)
                if ratio>0:
                    used=sorted(set(pads))
                    gap,j=max((b-a if b>a else 8+b-a,b) for a,b in zip(used,used[1:]+used[:1]))
                    key=f"each_line_{8-gap}"
                    if key in self.images:
                        skin.guide(g,key,CX,CY,U*ratio,45*(j-1),self.guide_bounds[key])
                    elif gap<8:
                        arc(g,R*ratio,-67.5+45*(j-1),45*(8-gap),skin.GOLD,.92,1.9)
        for h,b,age,angle,suffix,double in heads:
            x,y=world(b[0],b[1])
            if h.length:
                u=U*scale*b[2]
                height=(max(0,b[7]-1.4)*U+1.4*u)
                end=height/2-.6825*u if b[8] else None
                if age>=0:
                    hue=skin.TINT[suffix]
                    arc(g,R,angle-112.5,45,hue,.92,4.4)
                    g.circle(*self.positions[h.pad],16*scale,hue,alpha=.22)
                skin.hold(g,x,y,angle,b[6]*u,height,suffix,age>=0,h.ex,end)
            else:
                skin.head(g,x,y,U*scale*b[2],angle-b[3],suffix,h.star,double,h.ex)
        borders=set()
        for sid,pos,b,suffix,held in touches:
            skin.touch(g,*pos,b,U,scale,suffix,held,1 if sid in borders else stack[sid])
            borders.add(sid)
        for x,y,age,brk,touch in effects:
            if touch and "touch_just" in self.images:
                skin.draw(g,"touch_just",x,y,U*scale,alpha=1-age/.165)
            skin.contact(g,x,y,age,scale,brk,touch)
