"""Opening song information and end-of-chart scores shared by both layouts."""
import skia as sk
from .draw import WHITE, LIGHT, BLACK, rect, paint, clamp
from .notes import score_details
from .timing import num

MINT=0x75E8CA
PINK=0xFFA1C7
GOLD=0xFFC574


class OpeningCard:
    """Use the existing count-in interval without adding time to the song."""
    def __init__(self,tl,art):
        self.enabled=bool(tl.clock_times)
        if not self.enabled:
            return
        self.start=tl.clock_times[0]
        self.end=tl.clock_times[-1]+60/tl.clock_bpm
        self.bpm=num(tl.clock_bpm)
        self.info=tl.info
        # Keep a small copy at the largest display size, independent of frame count.
        self.art=art.resize(288,288,sk.SamplingOptions(sk.CubicResampler.Mitchell())) if art else None

    def opacity(self,t,stage=None):
        if not self.enabled or t<self.start or t>=self.end:
            return 0.
        # The score panel can stay up during the last beat. Clear the centre
        # before even the first frame of a note, including after a live speed change.
        end=self.end if stage is None else min(self.end,stage.first_visible)
        if t>=end or end-self.start<.08:
            return 0.
        fade=min(.20,(end-self.start)*.28)
        a=clamp((end-t)/fade)
        return a*a*(3-2*a)

    def draw(self,g,a):
        m=self.info
        g.c.save()
        g.c.translate(340,440)
        if a<1:
            g.c.saveLayerAlpha(rect(-207,-207,414,414),round(255*a))
        g.circle(0,0,205,0x060813,alpha=.84)
        if self.art:
            g.c.save()
            g.c.clipRRect(sk.RRect.MakeRectXY(rect(-72,-174,144,144),7,7),sk.ClipOp.kIntersect,True)
            g.image(self.art,-72,-174,144,144)
            g.c.restore()
        y=0 if self.art else -69
        g.text(0,y+2,m["title"],26,WHITE,"center",353)
        for baseline,caption,key in ((37,"ARTIST","artist"),(66,"DESIGNER","designer")):
            g.text(-154,y+baseline,caption,15,LIGHT)
            g.text(154,y+baseline,m[key],19,WHITE,"right",222)
        g.fill(-141,y+86,282,1,0x4A4C59)
        bpm_label="BPM" if self.bpm==m["base"] else "START BPM"
        for x,label,value,color in ((-64,bpm_label,self.bpm,MINT),
                                    (64,m["difficulty"].upper(),m["level"],WHITE)):
            g.text(x,y+112,label,15,LIGHT,"center",116)
            g.text(x,y+149,value,34,color,"center",110)
        if a<1:
            g.c.restore()
        g.c.restore()


class EndCard:
    def __init__(self,tl,counts):
        self.counts=counts
        self.last=tl.chart.last_sound
        tail=max(.01,tl.end-self.last)
        self.delay=min(.32,.14*tail)
        self.fade=min(.28,.22*tail)
        score=score_details(counts)

        def loss(name):
            value=score[name]
            return f"−{value:.4f}%" if value is not None else "—"

        budget=score["sss_plus"]
        self.limit=f'{score["whole_greats"]} 粉' if budget is not None else "—"
        self.equivalent=("折合 "+f"{budget:.3f}".rstrip("0").rstrip(".")+" 粉"
                         if budget is not None else "无 BREAK")
        self.rows=(("TAP GREAT",loss("tap_great"),PINK),
                   ("BREAK PERFECT · 50 落",loss("break_50"),GOLD))

    def opacity(self,t):
        a=clamp((t-self.last-self.delay)/self.fade)
        return a*a*(3-2*a)

    def totals(self,g,a):
        g.circle(340,438,203,BLACK,0,a*.79)
        g.text(340,339,"TOTAL NOTES",20,LIGHT,"center",200,a)
        g.text(340,392,self.counts["total"],52,WHITE,"center",240,a)
        for j,(key,title) in enumerate(zip(("tap","hold","slide","touch","brk"),("TAP","HOLD","SLIDE","TOUCH","BREAK"))):
            g.text(246,435+31*j,title,21,LIGHT,"left",120,a)
            g.text(434,435+31*j,self.counts[key],22,WHITE,"right",90,a)

    def scores(self,g,a,x,y,w,*,replace_panel=False):
        # In close-up mode the speed readout sits directly under this card.
        # Fade the score text away before revealing a second set of numbers.
        bg=clamp(2*a) if replace_panel else a
        g.c.drawRoundRect(rect(x,y,w,258),18,18,paint(0x14161D,0,round(bg*255)))
        if replace_panel:
            a=clamp(2*a-1)
            if not a:return
        left=x+28
        right=x+w-28
        g.text(left,y+58,"SSS+容错",30,WHITE,alpha=a)
        g.text(right,y+59,self.limit,43,MINT,"right",200,a)
        g.text(right,y+95,self.equivalent,22,LIGHT,"right",300,a)
        g.fill(left,y+118,w-56,1.5,0x393E4C,a)
        for j,(title,loss,hue) in enumerate(self.rows):
            baseline=y+169+j*55
            g.circle(left+5,baseline-10,5,hue,alpha=a)
            g.text(left+22,baseline,title,23,WHITE,limit=w-268,alpha=a)
            g.text(right,baseline,loss,31,hue,"right",180,a)
