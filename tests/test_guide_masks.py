"""Check sparse guide rendering against drawing the original full textures."""
from unittest.mock import patch

import numpy as np
import skia as sk

from fixtures import RenderTest
from studio import raster, skin
from studio.draw import rect, SAMPLING
from studio.stage import CX,CY
from studio.focus import FocusFilm
from studio.simai import parse
from studio.timing import Timeline
from studio.video import Film


def draw_full(g,name,x,y,unit,angle,masks,alpha=1.):
    skin.draw(g,name,x,y,unit,angle,alpha)


class GuideTests(RenderTest):
    def test_compositor_checks_bounds_and_matches_translucent_pixels(self):
        rng=np.random.default_rng(182)
        f=Film(Timeline(parse("&inote_5=(120){4}1,2,E")),540)
        g=f.g
        f.place_stage()
        src=sk.Surface(780,780)
        pm=sk.Pixmap()
        self.assertTrue(src.peekPixels(pm))
        raw=np.asarray(pm)
        raw[:]=rng.integers(0,256,raw.shape,dtype=np.uint8)
        raw[:,:,:3]=np.minimum(raw[:,:,:3],raw[:,:,3:])
        bg=rng.integers(0,256,g.data.shape,dtype=np.uint8)
        bg[:,:,3]=255
        g.data[:]=bg
        dest=rect(CX-300,CY-300,600,600)
        g.c.drawImageRect(src.makeImageSnapshot(),dest,SAMPLING)
        expected=g.data.copy()
        g.data[:]=bg
        self.assertTrue(raster.composite(g,src,dest))
        np.testing.assert_array_equal(g.data,expected)
        g.c.clipRect(rect(CX-24,CY-24,48,48))
        self.assertFalse(raster.composite(g,src,dest))
        np.testing.assert_array_equal(g.data,expected)
        g.c.restore()

    def test_native_composite_matches_skia(self):
        tl=Timeline(parse("&inote_5=(150){4},,,,1,2/6,3h[4:2],1w5[4:1],7b,C,E"))
        for h in (540,720,1080):
            f=Film(tl,h)
            seen=[]
            original=raster.composite
            def record(*args):
                used=original(*args)
                seen.append(used)
                return used
            for t in (1.22,1.47,1.83,2.04,2.65,2.98,3.27,3.61):
                with patch.object(raster,"composite",return_value=False):
                    full=f.frame(t).copy()
                with patch.object(raster,"composite",side_effect=record):
                    actual=f.frame(t)
                np.testing.assert_array_equal(full,actual)
            self.assertTrue(seen and all(seen))

    def test_dim_pixels_and_non_square_images(self):
        # A faint halo and isolated points near tile and texture boundaries.
        pixels=np.zeros((321,513,4),dtype=np.uint8)
        y=np.array([0,160,192,229,320])
        x=np.array([512,256,64,384,0])
        pixels[y,x,3]=[1,255,3,1,127]
        image=sk.Image.fromarray(pixels)
        for base in (0,22.5):
            masks=skin.guide_masks(image,base)
            self.assertEqual(set(masks),{base+45*i for i in range(8)})
            for angle,spans in masks.items():
                r=np.deg2rad(angle)
                u=np.cos(r)*(x-256)-np.sin(r)*(y-160)
                v=np.sin(r)*(x-256)+np.cos(r)*(y-160)
                left,top,right,bottom=spans.T
                for a,b in zip(u,v):
                    self.assertTrue(((left<=a+.001)&(top<=b+.001)&
                                     (right>=a-.001)&(bottom>=b-.001)).any())

    def test_small_dense_and_empty_guides_draw_normally(self):
        for size,alpha in ((64,120),(512,0),(512,127),(512,255)):
            pixels=np.full((size,size,4),alpha,dtype=np.uint8)
            masks=skin.guide_masks(sk.Image.fromarray(pixels),0)
            self.assertEqual(masks,{})
            with patch.object(skin,"draw") as draw:
                skin.guide(None,"arc",0,0,35,22.5,masks,.8)
                draw.assert_called_once_with(None,"arc",0,0,35,22.5,.8)

    def test_dense_opening_preserves_both_layouts(self):
        tl=Timeline(parse("&inote_5=(150){1},,{48}8,1/7,2/6,3/5,4,,,,E"))
        for factory,height in ((Film,1080),(FocusFilm,720)):
            film=factory(tl,height,None)
            masks=film.stage.guide_bounds
            self.assertEqual(len(masks["arc_each"]),8)
            self.assertEqual(len(masks["each_line_4"]),8)
            for dt in (-.33,-.14,-.01,.05):
                t=tl.times[0]+dt
                with patch.object(skin,"guide",side_effect=draw_full) as draw:
                    full=film.frame(t).copy()
                    self.assertGreater(draw.call_count,0)
                clipped=film.frame(t)
                delta=np.abs(np.subtract(full,clipped,dtype=np.int16))
                # Clipping can change the final rounding of filtered edge pixels.
                self.assertLess(delta.mean(),.001)
                self.assertLessEqual(delta.max(),16)
