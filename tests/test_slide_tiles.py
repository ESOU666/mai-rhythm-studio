"""Regression tests for the fixed slide arrows and their moving guide stars."""
from unittest.mock import patch

import numpy as np
import skia as sk

from fixtures import RenderTest
from studio import skin
from studio.draw import Drawing
from studio.focus import FocusFilm
from studio.simai import parse
from studio.timing import Timeline
from studio.video import Film


def direct(*args,**kwargs):
    return skin.draw(*args,**kwargs)


class SlideTileTests(RenderTest):
    def setUp(self):
        c=parse("&inote_5=(150){4},,,,1-5[4:2]/4-8[4:2],,,1w5[4:2],,,1pp5[4:2],,2>6b[4:2],E")
        self.tl=Timeline(c)

    def test_fades_overlapping_bars_wifi_and_seeks(self):
        for factory,height in ((Film,1080),(FocusFilm,720)):
            f=factory(self.tl,height,None)
            tiles=f.stage.slide_tiles
            for delay in (-1.,.4,1.):
                f.stage.set_slide_delay(delay)
                for t in (1.48,1.99,2.65,3.46,4.48,5.06,3.22,1.75):
                    with patch.object(tiles,"draw",side_effect=direct):
                        expected=f.frame(t).copy()
                    actual=f.frame(t)
                    delta=np.abs(np.subtract(actual,expected,dtype=np.int16))
                    # The intermediate premultiplied 8-bit tile can round an
                    # edge differently. No change of position or opacity curve.
                    self.assertLess(delta.mean(),.12,(factory,t,delay))
                    self.assertLessEqual(delta.max(),16,(factory,t,delay))
                    self.assertLessEqual(tiles.bytes,tiles.LIMIT)

    def test_reuse_invalidation_and_bounded_storage(self):
        f=Film(self.tl,720)
        tiles=f.stage.slide_tiles
        first=f.frame(1.55).copy()
        cached=list(tiles.tiles.values())
        self.assertGreater(len(cached),0)
        f.stage.set_slide_delay(-1)
        f.frame(1.54)
        self.assertTrue(all(a is b for a,b in zip(cached,tiles.tiles.values())))
        f.stage.set_slide_delay(0)
        np.testing.assert_array_equal(first,f.frame(1.55))
        f540=Film(self.tl,540)
        f540.stage.slide_tiles=tiles
        f540.frame(1.55)
        self.assertFalse(any(a is b for a in cached for b in tiles.tiles.values()))
        tiles.LIMIT=100000
        f.frame(4.74)
        self.assertLessEqual(tiles.bytes,tiles.LIMIT)
        np.testing.assert_array_equal(first,f.frame(1.55))

    def test_wide_wifi_uses_one_raster_per_orientation(self):
        canvas=Drawing(1080)
        src=np.zeros((313,653,4),dtype=np.uint8)
        src[::7,:,1:]=210
        src[:,::23,2:]=255
        canvas.skin_images={"wifi_10":sk.Image.fromarray(src)}
        tiles=skin.SlideTiles()
        tiles.prepare(canvas)
        for angle in (0,45):
            args=(canvas,"wifi_10",800.3,500.7,115.375,angle,.63,True)
            canvas.c.clear(0xff000000)
            skin.draw(*args)
            reference=canvas.data.copy()
            with patch.object(skin,"draw",wraps=skin.draw) as draw:
                for _ in range(2):
                    canvas.c.clear(0xff000000)
                    tiles.draw(*args)
                self.assertEqual(draw.call_count,1)
            delta=np.abs(np.subtract(reference,canvas.data,dtype=np.int16))
            self.assertLess(delta.mean(),.12)
            self.assertLessEqual(delta.max(),16)
        self.assertEqual(len(tiles.tiles),2)
        self.assertLessEqual(tiles.bytes,tiles.LIMIT)
