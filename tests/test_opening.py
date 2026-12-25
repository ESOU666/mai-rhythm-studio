"""Keep the audio/transport origin independent of the numbered chart grid."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np
from PIL import Image

from fixtures import RenderTest
from studio.effects import SR, schedule
from studio.live import Monitor, pcm
from studio.produce import MIX_GAIN, resolve, report
from studio.simai import parse
from studio.timing import Timeline
from studio.video import Film
from checks import model


class OpeningTests(RenderTest):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.song=Path(tmp.name)
        self.first=8*60/201
        self.chart="&first=0\n&inote_5=(201){1},,{8}3,5,4,6,5h[4:1],,6,,E"
        (self.song/"maidata.txt").write_text(self.chart)
        self.settings={"start_beat":8,"segments":2,"intro":9.525}

    def test_first_segment_is_not_the_playback_clock(self):
        p=resolve(self.song,settings=self.settings)
        t=p.tl
        self.assertEqual(t.origin,0.)
        self.assertAlmostEqual(t.segment_origin,self.first)
        self.assertEqual(t.segment(self.first-.001),(0,0,1))
        self.assertEqual(t.segment(self.first),(1,1,8))
        self.assertEqual(t.points[0].bar,1)
        self.assertEqual(t.points[0].hits[0].pad,"3")
        self.assertEqual(t.total,2)
        self.assertAlmostEqual(t.film_start,self.first-9.525)
        self.assertAlmostEqual(t.times[0]-t.film_start,9.525)
        self.assertEqual(model(t,self.first)[0],2388)
        self.assertEqual(model(t,self.first,reference_clock=True)[0],0)
        self.assertAlmostEqual(report(p)["progress_seconds"],t.end)
        self.assertEqual(min(c.at for c in schedule(t)),round(self.first*SR))

    def test_preview_and_audio_start_at_track_zero(self):
        # A synthetic intro tone exists only before the first numbered bar.
        samples=np.zeros(4*SR,dtype="<i2")
        samples[:12000]=5000
        with wave.open(str(self.song/"track.wav"),"wb") as w:
            w.setparams((1,2,SR,0,"NONE","uncompressed"))
            w.writeframes(samples.tobytes())
        Image.new("RGB",(16,16),"blue").save(self.song/"bg.png")
        p=resolve(self.song,settings={**self.settings,"intro":0},mode="track")
        self.assertEqual(p.tl.film_start,0.)
        m=Monitor(p)
        self.addCleanup(m.close)
        film=Film(p.tl,540,p.artwork)
        for t in (0,1.98,self.first,0):
            self.assertEqual(bytes(m.request(f"frame {t} 540")),film.frame(t).tobytes())
        first=next(pcm(p,0,.1,1))
        self.assertGreater(float(first.min()),.01)
        self.assertLess(float(first.max()),MIX_GAIN)
        p.mode="answer"
        for speed in (.75,1.,1.5):
            audio=np.hstack(list(pcm(p,0,3,speed)))
            start=round(self.first*SR/speed)
            self.assertEqual(np.max(abs(audio[:,:start-2])),0.)
            self.assertGreater(np.max(abs(audio[:,start:start+3000])),.01)

    def test_offsets_and_invalid_first_bar(self):
        for offset in (-.3,0.,.3):
            t=Timeline(parse(self.chart,shift=offset))
            self.assertEqual(t.origin,min(0.,offset))
            self.assertAlmostEqual(t.times[0],self.first+offset)
        with self.assertRaises(ValueError):
            Timeline(parse(self.chart),{"start_beat":9})


if __name__=="__main__":
    unittest.main()
