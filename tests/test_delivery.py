"""Read the same pixels / PCM as independent checks of encoded deliverables."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from fixtures import RenderTest
from studio.audio import write_audio
from studio.produce import resolve,MIX_GAIN
from studio.simai import parse
from studio.timing import Timeline
from studio.video import Film,inset_bounds
from checks import audio
from checks import REGIONS,STRIP,read
from checks import measure
from checks import model
from checks import save_hits


def fixture():
    return Timeline(parse("&title=Test\n&inote_5=(120){4}1,2,3,4,(180)5,6,7,8,E"))


def luma(frame):
    return np.rint(frame[:,:,:3]@np.array([.2126,.7152,.0722],dtype="f")).astype("u1")


class OutputTests(RenderTest):
    def test_mixed_countdown_and_placeholder(self):
        tl=fixture()
        video=Film(tl)
        readings=[]
        times=[tl.film_start,tl.origin+.01,tl.origin+1.99,tl.origin+2.31,tl.end+.10]
        for t in times:
            frame=video.frame(t)
            readings.append(luma(np.vstack([frame[y:y+h,x:x+STRIP] for x,y,h in REGIONS])))
        data,confidence=read(np.stack(readings))
        self.assertGreater(confidence,.96)
        self.assertEqual(data,[model(tl,t) for t in times])
        self.assertNotEqual(data[1][-1],data[-1][-1])

    def test_read_eight_spokes(self):
        tl=fixture()
        video=Film(tl)
        readings=[]
        cases=[]
        for i,event in enumerate(tl.chart.events):
            frame=video.frame(event.time-.15)
            readings.append(luma(frame[96:768,84:756]))
            cases.append((i,i+1,150,145))
        values=measure(np.stack(readings),cases,zoom=1.30)
        self.assertEqual(len(values),8)
        expected=213.-(3.575*213./4.8)*.15/tl.flight
        self.assertTrue(np.all(abs(values[:,2]-expected)<1.5))
        self.assertTrue(np.all(values[:,3]>50.))

    def test_rhythm_panel_and_inset_bounds(self):
        tl=fixture()
        for height in (540,720,1080):
            scale=height/1080
            x,y,side=inset_bounds(height)
            self.assertEqual((x+side/2,y+side/2),(420*scale,432*scale))
            self.assertEqual((x%2,y%2,side%2),(0,0,0))
            self.assertLess(x+side,864*scale)
            self.assertLess(y+side,830*scale)
            self.assertAlmostEqual(side,570*1.3*scale,delta=2)
            film=Film(tl,height)
            frame=film.frame(tl.end)
            edge=round(1416*scale)
            for row in (20,856):
                before,after=frame[round(row*scale),edge-1:edge+1,:3]
                self.assertFalse(np.array_equal(before,after))
            # The progress fill and tempo markers both span the new width.
            change=tl.chart.tempos[1][0]
            marker=round(edge*(change-tl.origin)/(tl.end-tl.origin))
            self.assertGreater(frame[round(833*scale),marker,0],200)
            mid=tl.origin+(tl.end-tl.origin)/2
            frame=film.frame(mid)
            self.assertTrue(np.array_equal(frame[round(856*scale),edge//2,:3],[23,23,26]))
            self.assertFalse(np.array_equal(frame[round(856*scale),edge//2-1,:3],[23,23,26]))

    def test_regenerate_isolated_stem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            chart=path/"maidata.txt"
            chart.write_text("&title=Stem\n&inote_5=(120){4}1,1b,2x,C,4-8[4:1],E")
            job=resolve(chart,mode="answer",discover=False)
            sec=job.tl.film_end-job.tl.film_start
            target=save_hits(job,sec,path/"t.hits.flac")
            write_audio(path/"t.wav",job.tl,job.tl.film_start,sec,"mix",job.samples,MIX_GAIN*job.hit_volume)
            a=audio(target,0)
            self.assertGreater(float(abs(a).max()),.02)
            self.assertTrue(np.array_equal(a,audio(path/"t.wav",0)))


if __name__=="__main__":
    unittest.main()
