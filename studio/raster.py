"""Match Skia's 2x bilinear downsampling and source-over in one native pass."""
import ctypes as ct
from functools import lru_cache

import numpy as np
import skia as sk

from .draw import SAMPLING
from .majdata import binary


@lru_cache(maxsize=1)
def kernel():
    path=binary().with_name("MaiRaster"+binary().suffix)
    if not path.is_file():
        return None
    fn=ct.CDLL(str(path)).composite_rgba_2x
    ptr=ct.c_void_p
    fn.argtypes=[ptr,ct.c_int,ptr,ct.c_int,ptr,ptr]
    fn.restype=None
    return fn


@lru_cache(maxsize=3)
def _sampling(matrix,bounds,side):
    """Ask this Skia build for the subpixel phases of the real transform.

    A 1.30x stage transform can round to different weights along a row.
    Probe all positions once with a repeating two-pixel colour pattern.
    Cache only the sampling tables, never a canvas or a shared frame.
    """
    transform=sk.Matrix.MakeAll(*matrix)
    if not transform.isScaleTranslate():return None
    rect=sk.Rect.MakeLTRB(*bounds)
    box=transform.mapRect(rect)
    x,y=round(box.left()),round(box.top())
    if (abs(x-box.left())>.001 or abs(y-box.top())>.001
            or abs(box.width()-side)>.001 or abs(box.height()-side)>.001
            or not 0<=x<=1920-side or not 0<=y<=1080-side):
        return None
    src=np.empty((2*side,2*side,4),np.uint8)
    src[:2,:2]=(((0,0,255,255),(255,0,0,255)),((0,255,0,255),(255,255,0,255)))
    pairs=src.reshape(2*side,-1).view(np.uint64)
    pairs[::2]=pairs[0,0]
    pairs[1::2]=pairs[1,0]
    rgba=sk.ColorType.kRGBA_8888_ColorType
    image=sk.Image.fromarray(src,colorType=rgba,alphaType=sk.AlphaType.kPremul_AlphaType,copy=False)
    surface=sk.Surface.MakeRaster(sk.ImageInfo.Make(x+side,y+side,rgba,sk.AlphaType.kOpaque_AlphaType))
    canvas=surface.getCanvas()
    canvas.setMatrix(transform)
    canvas.drawImageRect(image,rect,SAMPLING)
    pm=sk.Pixmap()
    if not surface.peekPixels(pm):return None
    ref=np.asarray(pm)[y:,x:]
    wx=np.rint(ref[0,:,0]*(16/255)).astype(np.uint8).repeat(4)
    wy=np.rint(ref[:,0,1]*(16/255)).astype(np.uint8)
    # Verify the original samples, including the joint contribution of both
    # axes in blue. An unfamiliar sampling rule stays on the Skia path.
    check=np.zeros_like(ref)
    kernel()(src.ctypes.data,side,check.ctypes.data,check.strides[0],wx.ctypes.data,wy.ctypes.data)
    if not np.array_equal(check,ref):
        return None
    return x,y,wx,wy


def composite(g,layer,dest):
    """Write only to an opaque, unclipped, tightly packed destination."""
    fn=kernel()
    side=layer.width()//2
    if (fn is None or side not in (390,520,780) or layer.height()!=2*side or layer.width()!=2*side
            or layer.imageInfo().colorType()!=sk.ColorType.kRGBA_8888_ColorType
            or not g.c.isClipRect() or g.c.getDeviceClipBounds()!=sk.IRect.MakeWH(g.width,g.height)
            or g.data.dtype!=np.uint8 or not g.data.flags.c_contiguous
            or g.data.shape!=(g.height,g.width,4) or not g.data.flags.writeable):
        return False
    plan=_sampling(tuple(g.c.getTotalMatrix().get9()),tuple(dest),side)
    if plan is None:return False
    x,y,wx,wy=plan
    pm=sk.Pixmap()
    if (x+side>g.width or y+side>g.height or not layer.peekPixels(pm)
            or pm.rowBytes()!=side*8):
        return False
    src=np.asarray(pm)
    stride=g.data.strides[0]
    fn(src.ctypes.data,side,g.data.ctypes.data+y*stride+x*4,stride,wx.ctypes.data,wy.ctypes.data)
    return True
