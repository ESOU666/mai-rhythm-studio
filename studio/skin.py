"""Composite the supplied MajdataPlay texture atlas in its native 100 PPU units."""
from functools import lru_cache
from math import pi, cos, sin

import skia as sk
import numpy as np
from .draw import WHITE, rect, paint, clamp

SAMPLING=sk.SamplingOptions(sk.FilterMode.kLinear,sk.MipmapMode.kLinear)
GUIDE_SAMPLING=sk.SamplingOptions(sk.FilterMode.kLinear,sk.MipmapMode.kNearest)
PINK, GOLD, BREAK, BLUE, CYAN=0xec74bd,0xffdf2e,0xff710c,0x35bfff,0x09f3fa
TINT={"":PINK,"_each":GOLD,"_break":BREAK}


def guide_masks(image,offset):
    """Find occupied rows of tiles at the eight possible guide orientations.

    The source is often a 1080-square transparent canvas with a thin arc.
    Keep every nonzero alpha, including the faintest glow. Precompute before
    playback rather than at the first chord.
    """
    w,h=image.width(),image.height()
    if image.isOpaque() or min(w,h)<256 or max(w,h)>2048:
        return {}
    a=image.toarray(colorType=sk.ColorType.kRGBA_8888_ColorType)[:,:,3]
    count=np.count_nonzero(a)
    if not count or count>min(200000,w*h//5):
        return {}
    y,x=np.nonzero(a)
    x=x.astype('f')+.5-w/2
    y=y.astype('f')+.5-h/2
    block=32
    origin=(w+h)//(2*block)+2
    masks={}
    for angle in (offset,offset+45):
        c,s=cos(angle*pi/180),sin(angle*pi/180)
        u,v=c*x-s*y,s*x+c*y
        used=np.zeros((2*origin,2*origin),dtype=bool)
        used[np.floor(v/block).astype(int)+origin,np.floor(u/block).astype(int)+origin]=True
        for i in range(4):
            row,col=np.nonzero(np.diff(used,axis=1,prepend=False,append=False))
            spans=np.column_stack((col[::2],row[::2],col[1::2],row[::2]+1))
            masks[angle+90*i]=(spans.astype('f')-origin)*block
            used=np.rot90(used,-1)
    return masks


def guide(g,name,x,y,unit,angle,masks,alpha=1.):
    """Limit blending to occupied tiles, preserving the original image transform."""
    spans=masks.get(angle)
    if spans is None:
        return draw(g,name,x,y,unit,angle,alpha)
    mat=g.c.getTotalMatrix()
    scale=mat.getScaleX()*unit/100
    if (scale<.08 or not mat.isScaleTranslate()
            or mat.getScaleX()!=mat.getScaleY()):
        return draw(g,name,x,y,unit,angle,alpha)
    cx,cy=mat.mapXY(x,y)
    # Protect the pixel footprint, bilinear filtering and the selected mip.
    pad=4+2*scale
    bounds=spans*scale+np.array((cx-pad,cy-pad,cx+pad,cy+pad),dtype='f')
    region=sk.Region()
    region.setRects([sk.IRect(*r) for r in np.rint(bounds).astype('i').tolist()])
    g.c.save()
    g.c.clipRegion(region)
    draw(g,name,x,y,unit,angle,alpha)
    g.c.restore()


@lru_cache(maxsize=2048)
def brush(alpha,tint=None):
    if tint is None:
        return paint(WHITE,0,alpha)
    # SkinManager._tapAndHoldExEffects and _starExEffects
    color=sk.ColorFilters.Blend(0xff000000|tint,sk.BlendMode.kModulate)
    return sk.Paint(AntiAlias=True,Alphaf=alpha/255,ColorFilter=color)


def draw(g,name,x,y,unit,angle=0.,alpha=1.,flip=False,tint=None):
    if alpha<=0 or unit<.08:
        return
    image=g.skin_images[name]
    sampling=GUIDE_SAMPLING if image.width()>=900 else SAMPLING
    w,h=image.width()*unit/100,image.height()*unit/100
    ink=brush(round(255*clamp(alpha)),tint)
    if angle or flip:
        g.c.save()
        g.c.translate(x,y)
        if angle:g.c.rotate(angle)
        if flip:g.c.scale(-1,1)
        g.c.drawImageRect(image,rect(-w/2,-h/2,w,h),sampling,ink)
        g.c.restore()
    else:
        g.c.drawImageRect(image,rect(x-w/2,y-h/2,w,h),sampling,ink)


def head(g,x,y,unit,angle,suffix,star=False,double=False,ex=False,alpha=1.):
    kind="star" if star else "tap"
    tail="_double" if double and star else ""
    draw(g,kind+suffix+tail,x,y,unit,angle,alpha)
    if ex:
        tint=0xfffe77 if suffix else WHITE if star else 0xfface1
        draw(g,kind+"_ex"+tail,x,y,unit,angle,alpha,tint=tint)


def hold(g,x,y,angle,width,height,suffix,active,ex,end):
    if width<.35 or height<.35:
        return
    g.c.save()
    g.c.translate(x,y)
    g.c.rotate(angle)
    def slices(name,tint=None):
        im=g.skin_images[name]
        # CustomSkin.QueueAtlasElements gives HOLD 58-pixel top/bottom borders.
        border=min(58.,(im.height()-1)/2)
        cap=min(width*border/122,height*.5)
        h=im.height()
        for a,b,lo,hi in ((0,border,-height/2,-height/2+cap),
                          (border,h-border,-height/2+cap,height/2-cap),
                          (h-border,h,height/2-cap,height/2)):
            if hi<=lo:
                continue
            src=rect(0,a,im.width(),b-a)
            dst=rect(-width/2,lo,width,hi-lo+.18)
            g.c.drawImageRect(im,src,dst,SAMPLING,brush(255,tint))
    body="hold"+suffix
    if end is not None and "hold_end"+suffix in g.skin_images:
        draw(g,"hold_end"+suffix,0,end,width/1.22)
    slices(body+"_on" if active and body+"_on" in g.skin_images else body)
    if ex:
        slices("hold_ex",0xfffe77 if suffix else 0xfface1)
    g.c.restore()


def touch(g,x,y,pose,unit,scale,suffix,held,stack):
    if not pose[3]:
        return
    size=unit*scale
    alpha=pose[2]
    g.c.save()
    g.c.translate(x,y)
    if stack>1:
        for n in (2,3):
            if stack<n:break
            key=f"touch_border_{n}"+suffix
            if key in g.skin_images:
                draw(g,key,0,0,size)
    if held and pose[4] and pose[5]>0:
        key="touchhold_break_border" if suffix=="_break" else "touchhold_border"
        g.c.save()
        sector=sk.Path().moveTo(0,0)
        sector.arcTo(rect(-2*size,-2*size,4*size,4*size),-90,359.999*pose[5],False)
        g.c.clipPath(sector.close(),True)
        draw(g,key,0,0,size)
        g.c.restore()
    for i in range(4):
        u,v=pose[6+2*i],pose[7+2*i]
        theta=(45 if held else 0)+90*i
        if held:
            name=("touchhold_break_" if suffix=="_break" else "touchhold_")+str(i)
        else:
            name="touch"+suffix
        draw(g,name,u*unit,-v*unit,size,180+theta,alpha)
    draw(g,"touch_point"+suffix,0,0,size)
    g.c.restore()


def contact(g,x,y,age,scale,brk,touch=False):
    # The distributed skin does not contain Unity's particle systems. Keep a
    # short, separate light pulse at the contact, never an alternate note.
    if not 0<=age<.165:
        return
    t=age/.165
    gain=(1-t)**1.4
    span=scale*(.7 if touch else 1)
    hue=0xff8645 if brk else 0xffe760
    g.circle(x,y,span*(15+25*t),hue,span*10,gain*.23)
    g.circle(x,y,span*(12+26*t),0xfff492,span*2.6,gain*.88)
    for j in range(6):
        a=j*pi/3+t*.74+.4
        k=span*(10+30*(1-(1-t)**2))
        dx,dy=cos(a),sin(a)
        g.line(x+dx*k*.72,y+dy*k*.72,x+dx*k,y+dy*k,hue,3*span,gain)
    g.circle(x,y,span*11*(1-t),WHITE,alpha=.87*gain)


def firework(g,x,y,age):
    if not 0<=age<.49:
        return
    u=age/.49
    for j in range(12):
        a=2*pi*j/12+.38
        distance=12+(72 if j%2 else 98)*(1-(1-u)**2)
        dx,dy=cos(a)*distance,sin(a)*distance
        hue=(0xfecc24,0xa597ff,CYAN,PINK)[j%4]
        g.line(x+.81*dx,y+.81*dy,x+dx,y+dy,hue,3*(1-u),1-u)
        g.circle(x+dx,y+dy,4*(1-u),hue,alpha=1-u)
        g.circle(x+dx,y+dy,1.8*(1-u),WHITE,alpha=1-u)
