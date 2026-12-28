"""Resolution-independent drawing, with a fixed reference canvas of 1920 × 1080."""
from functools import lru_cache
from pathlib import Path
import numpy as np
import skia as sk
from PIL import Image, ImageOps
from .numerals import numbers

WHITE, BLACK, LIGHT, PANEL = 0xffffff, 0, 0xb9b8bf, 0x17171a
MONO = sk.Typeface.MakeFromFile(str(Path(__file__).parent/"fonts/SourceCodePro-Regular.ttf"))
if MONO is None:
    raise RuntimeError("缺少 studio/fonts/SourceCodePro-Regular.ttf")
MANAGER = sk.FontMgr.RefDefault()
SAMPLING = sk.SamplingOptions(sk.FilterMode.kLinear)


def clamp(v):
    return min(1., max(0., v))


@lru_cache(maxsize=2048)
def paint(col, width=0., a=255):
    p = sk.Paint(Color=(a<<24)|col,AntiAlias=True)
    if width:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(width)
        p.setStrokeJoin(sk.Paint.kRound_Join)
        p.setStrokeCap(sk.Paint.kRound_Cap)
    return p


def font(size, face=MONO):
    f = sk.Font(face, float(size))
    f.setSubpixel(True)
    f.setEdging(sk.Font.Edging.kAntiAlias)
    f.setHinting(sk.FontHinting.kNone)
    return f


@lru_cache(maxsize=256)
def face_for(char):
    if ord(char)<128 or MONO.unicharToGlyph(ord(char)):
        return MONO
    return MANAGER.matchFamilyStyleCharacter("",sk.FontStyle(),["zh-Hans","ja"],ord(char)) or MONO


@lru_cache(maxsize=2048)
def runs(value, size):
    if value.isascii():
        f = font(size)
        return [(value,f,f.measureText(value))]
    groups = []
    for ch in value:
        face = face_for(ch)
        if not groups or groups[-1][0] != face:
            groups.append([face,ch])
        else:
            groups[-1][1]+=ch
    output = []
    for face,value in groups:
        f = font(size,face)
        output.append((value,f,f.measureText(value)))
    return output


def rect(x,y,w,h):
    return sk.Rect.MakeXYWH(x,y,w,h)


def path(coords,close=True):
    p = sk.Path()
    for i,pt in enumerate(coords):
        if i:
            p.lineTo(*pt)
        else:
            p.moveTo(*pt)
    if close:
        p.close()
    return p


def cover_image(filename):
    if filename:
        with Image.open(filename) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image = ImageOps.pad(image,(640,640),method=Image.Resampling.LANCZOS,color="#0b0b10")
            return sk.Image.fromarray(np.asarray(image),colorType=sk.ColorType.kRGBA_8888_ColorType)
    return None


class Drawing:
    def __init__(self,height,buffer=None,offset=0):
        self.height,self.width = height,height*16//9
        self.scale = height/1080.
        self.shared = buffer is not None
        self.data = np.ndarray((height,self.width,4),dtype=np.uint8,buffer=buffer,offset=offset)
        info = sk.ImageInfo.Make(self.width,height,sk.ColorType.kRGBA_8888_ColorType,sk.AlphaType.kOpaque_AlphaType)
        self.surface = sk.Surface.MakeRasterDirect(info,self.data,self.width*4)
        self.c = self.surface.getCanvas()
        self.c.scale(self.scale,self.scale)
        # A shared slot will be fully overwritten by the film backdrop.
        if not self.shared:
            self.c.clear(0xff000000)

    def circle(self,x,y,r,col,width=0,alpha=1.):
        self.c.drawCircle(x,y,r,paint(col,width,int(255*clamp(alpha))))

    def line(self,x,y,u,v,col,width=1.,alpha=1.):
        self.c.drawLine(x,y,u,v,paint(col,width,int(255*clamp(alpha))))

    def fill(self,x,y,w,h,col,alpha=1.):
        if w>0 and h>0:
            self.c.drawRect(rect(x,y,w,h),paint(col,0,int(255*clamp(alpha))))

    def poly(self,points,col,stroke=0,alpha=1.,closed=True):
        self.c.drawPath(path(points,closed),paint(col,stroke,int(255*clamp(alpha))))

    def text(self,x,baseline,value,size,col=WHITE,align="left",limit=None,alpha=1.):
        value = str(value)
        right=numbers(self.c,x,baseline,value,size,col,align,limit,int(255*clamp(alpha)))
        if right is not None:return right
        glyphs = runs(value,size)
        width = sum(w for v,f,w in glyphs)
        if limit and width>limit:
            scale = limit/width
            if scale<.55:
                value = value[:max(1,int(len(value)*scale/.55)-2)]+"…"
                return self.text(x,baseline,value,size*.55,col,align,limit,alpha)
            glyphs = runs(value,round(size*scale,2))
            width = sum(w for v,f,w in glyphs)
        if align=="center":
            x-=width/2
        elif align=="right":
            x-=width
        brush = paint(col,0,int(255*clamp(alpha)))
        for value,f,w in glyphs:
            self.c.drawString(value,x,baseline,f,brush)
            x+=w
        return x

    def image(self,im,x,y,w,h,opacity=1.):
        self.c.drawImageRect(im,rect(x,y,w,h),SAMPLING,paint(WHITE,0,int(255*clamp(opacity))))
