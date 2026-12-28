"""Note travel uses wall time only when the player asks to keep scroll speed."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from checks import audio
from fixtures import RenderTest
from studio.live import Monitor
from studio.majdata import playback_chart
from studio.produce import resolve, report, encode
from studio.simai import parse
from studio.speed import slide_level
from studio.stage import Stage
from studio.timing import Timeline
from studio.video import Film


class NoteSpeedTests(RenderTest):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.file=self.root/"maidata.txt"
        self.file.write_text("&title=Travel\n&inote_5=(120){4},,,,1/B2,,,,1-5[4:1]-3[4:2],,,,2w6[4:2],,E")

    def test_native_scale_does_not_mutate_source(self):
        source=parse("&first=-0.37\n&inote_5=(120){4}1h[4:2]/Ch[8:1],1-5[4:1]-3[4:2],"
                     "(195.4){8}2w6[4:2],3,4,E")
        original=deepcopy(source)
        for requested in (.25,.73,.75,1.,1.5,4.):
            c,r=playback_chart(source,requested)
            self.assertEqual(r,float(np.float32(requested)))
            self.assertEqual(c.count(),original.count())
            self.assertEqual(c.beats,original.beats)
            for t,beat,bpm in c.tempos:
                self.assertAlmostEqual(t*r,source.sec(beat),10)
                self.assertAlmostEqual(bpm/r,source.tempos[source.tempo_index(t*r+1e-8)][2])
            self.assertAlmostEqual(c.last_sound*r,source.last_sound,10)
            self.assertAlmostEqual(c.end*r,source.end,10)
            np.testing.assert_allclose(np.array(c.times)*r,source.times,atol=1e-10,rtol=0)
            for (_,h),(_,o) in zip(c.holds,original.holds):
                self.assertAlmostEqual(h.length*r,o.length,10)
            for slide,ref in zip(c.slides,original.slides):
                self.assertAlmostEqual(slide.head*r,ref.head,10)
                self.assertAlmostEqual(slide.wait*r,ref.wait,10)
                self.assertAlmostEqual(slide.end*r,ref.end,10)
                for leg,old in zip(slide.legs,ref.legs):
                    self.assertAlmostEqual(leg.seconds*r,old.seconds,10)
        self.assertEqual(source,original)

    def test_physical_tap_and_touch_travel(self):
        p=resolve(self.file,layout="focus",export_speed=.5)
        self.assertFalse(p.keep_note_speed)
        self.assertEqual(report(p)["playback_approach_seconds"],2*p.tl.approach)
        # Isolate the note area. The time strip on the right shows source time.
        reference=p.film(540)
        hit=p.tl.chart.times[0]
        self.assertEqual(hit,2.)
        for rate in (.5,.75,1.,1.5):
            locked=resolve(self.file,layout="focus",export_speed=rate,keep_note_speed=True)
            self.assertAlmostEqual(report(locked)["playback_touch_seconds"],p.tl.touch_time)
            f=locked.film(540)
            for before in (.52,.34,.18,.075,0):
                target=reference.frame(hit-before)[:,:535].copy()
                actual=f.frame(hit-rate*before)[:,:535].copy()
                np.testing.assert_array_equal(actual,target)
            if rate!=1:
                self.assertFalse(np.array_equal(reference.frame(hit-.2)[:,:535],f.frame(hit-.2)[:,:535]))

    def test_slide_levels_and_native_fades(self):
        for bad in (None,"",-.03,-1.1,1.01,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                slide_level(bad)
        for speed in (1.,6.75,7.,10.):
            tl=Timeline(parse("&inote_5=(120){4}1-5[4:2],1w5[4:2],E"),{"tap_speed":speed})
            self.assertEqual(tl.slide_delay,0)
            stage=Stage(tl,.75)
            for path,*_ in stage.slider:
                s=path.source
                at=s.wait+.4*s.duration
                pose=path.frame(at,stage.speed,stage.offset)[:14]
                for i in range(21):
                    stage.set_slide_delay((i-10)/10)
                    expected=tl.approach*(21-i)/21
                    self.assertAlmostEqual(stage.slide_lead,expected)
                    early=path.frame(-expected-.001,stage.speed,stage.offset)
                    late=path.frame(-expected+.001,stage.speed,stage.offset)
                    self.assertAlmostEqual(early[14],-expected,6)
                    self.assertEqual(early[0],0.)
                    self.assertGreater(late[0],0.)
                    self.assertEqual(path.frame(at,stage.speed,stage.offset)[:14],pose)
        p=resolve(self.file,settings={"slide_delay":-.3,"slide_offset":.025})
        self.assertAlmostEqual(p.tl.slide_lead,p.tl.approach*14/21-.025)
        with self.assertRaisesRegex(ValueError,"外部视频"):
            resolve(self.file,preview=self.file,keep_note_speed=True)

    def test_live_switch_and_seek_reuse_paths(self):
        for layout in ("rhythm","focus"):
            p=resolve(self.file,layout=layout,export_speed=.75,keep_note_speed=True)
            m=Monitor(p)
            self.addCleanup(m.close)
            original=bytes(m.request("frame 3.81 540"))
            scene=m.scenes[540]
            ids=[path.id for path,*_ in scene.stage.slider]
            for rate,delay in [(.75,-1.),(1.,1.),(.73,-.3),(1.5,.4),(.75,0.)]:
                ref=p.film(540,note_rate=rate)
                ref.stage.set_slide_delay(delay)
                for t in (3.81,5.3,6.55,5.1,4.,1.82):
                    actual=m.request(f"frame {t} 540 {rate} {delay}")
                    self.assertTrue(bytes(actual)==ref.frame(t).tobytes(),(layout,rate,delay,t))
                self.assertIs(scene,m.scenes[540])
                self.assertEqual(ids,[path.id for path,*_ in scene.stage.slider])
            self.assertTrue(bytes(m.request("frame 3.81 540"))==original)
            self.assertEqual(p.tl.slide_delay,0.)
            self.assertEqual(p.tl.chart.slides[0].head,4.)

    def test_movie_matches_live_and_keeps_audio(self):
        tracks=[]
        for keep in (False,True):
            p=resolve(self.file,mode="answer",export_speed=.75,keep_note_speed=keep,
                      scales={"slide_delay":-.4})
            monitor=Monitor(p)
            self.addCleanup(monitor.close)
            frames=[]
            class Compared(Film):
                def frame(inner,t):
                    frame=super().frame(t)
                    actual=monitor.request(f"frame {t-p.tl.origin} 540 {p.note_rate} -0.4")
                    frames.append(frame.tobytes()==bytes(actual))
                    return frame
            movie=self.root/f"clip-{keep}.mp4"
            result=encode(p,movie,30,540,start=3.7,duration=.45,film_factory=Compared)
            self.assertEqual(result["keep_note_speed"],keep)
            self.assertEqual(result["frames"],18)
            self.assertEqual(frames,[True]*18)
            tracks.append(audio(movie,0))
        self.assertGreater(np.abs(tracks[0]).max(),.01)
        np.testing.assert_array_equal(*tracks)
