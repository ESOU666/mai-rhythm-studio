"""Offline regressions for rendering, timeline settings and custom samples."""
import tempfile
import wave
import zipfile
from pathlib import Path

import numpy as np

from fixtures import RenderTest
from studio.audio import write_audio
from studio.effects import bundled, GAINS, events, sound
from studio.package import unpack
from studio.produce import resolve,report
from studio.simai import parse
from studio.speed import level, tap_flight, touch_duration, nearest_speed
from studio.stage import Stage
from studio.timing import Timeline
from studio.video import Film
from checks import find


def chart():
    return parse("&title=Timings\n&inote_5=(150){4}1/5,2h[4:2],B3,4,2-6[4:1],,Cf,,E")


def render_wave(folder,tl,name,files=None,volume=1,duration=3.2,start=0):
    path=folder/name
    write_audio(path,tl,start,duration,"answer",files,volume)
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()),"<i2").reshape(-1,2).astype(float)


def local_sound(path):
    t=np.arange(3360)/48000
    tone=(np.sin(t*2*np.pi*730.)*12345).astype("<i2")
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,48000,0,"NONE","uncompressed"))
        w.writeframes(tone.tobytes())
    return tone


class FlowTests(RenderTest):
    def test_levels(self):
        values=[i/4 for i in range(4,41)]
        for x in values:
            self.assertEqual(level(x),x)
            self.assertEqual(nearest_speed(213*(1-1.225/4.8)/tap_flight(x)),x)
        for x,y in zip(values,values[1:]):
            self.assertGreater(tap_flight(x),tap_flight(y))
            self.assertGreater(touch_duration(x),touch_duration(y))
        for val in (.75,0,6.8,10.25,None,"nan",float("inf")):
            with self.assertRaises(ValueError):level(val)

    def test_independent_speeds(self):
        a,b,c=[Timeline(chart(),{"tap_speed":s}) for s in (6.75,7,7.5)]
        self.assertGreater(a.approach,b.approach)
        self.assertGreater(b.approach,c.approach)
        # With a fixed strike time, a faster head begins later and therefore
        # has farther to travel at 180 ms before impact.
        self.assertGreater(Stage(a).state(.18)[1],Stage(b).state(.18)[1])
        self.assertGreater(Stage(b).state(.18)[1],Stage(c).state(.18)[1])
        for tl in (a,b,c):
            self.assertEqual(Stage(tl).state(0),(1.,1.))
            self.assertEqual(a.times,tl.times)
            self.assertEqual(a.chart.slides,tl.chart.slides)
            self.assertEqual(a.touch_time,tl.touch_time)
            self.assertEqual(a.lane_x(1,.5),tl.lane_x(1,.5))
            self.assertEqual(a.film_start,tl.film_start)
            self.assertEqual(a.film_end,tl.film_end)
            self.assertEqual(events(a),events(tl))
        d=Timeline(chart(),{"touch_speed":6,"speed":1.15,"slide_offset":.08})
        self.assertGreater(d.touch_time,b.touch_time)
        self.assertEqual(d.approach,b.approach)
        self.assertAlmostEqual(d.slide_lead+.08,b.slide_lead)
        self.assertAlmostEqual(d.lane_x(1,0),300+960*1.15)
        self.assertEqual(d.times,b.times)

    def test_clock_independent_of_display_tempo(self):
        c=parse("&title=Half\n&inote_5=(200){4}1,2,(25){8},(200){4}4,5,E")
        t=Timeline(c,{"display_bpm":200})
        self.assertEqual(len(c.tempos),3)
        self.assertEqual(len(t.source_chart.tempos),3)
        self.assertEqual(len(t.chart.tempos),1)
        self.assertEqual(c.times,t.chart.times)
        self.assertEqual(t.chart.events[2].beat,6.)
        self.assertEqual(t.chart.count(),c.count())

    def test_guides_not_sound_or_points(self):
        t=Timeline(chart())
        u=Timeline(chart(),{"guide_gaps":[1],"small":[2],"hide":[4],"inverse_fraction":True})
        self.assertEqual(u.guides,[.2])
        self.assertTrue(u.points[1].small)
        self.assertTrue(u.points[3].hidden)
        self.assertEqual(u.times,t.times)
        self.assertEqual(events(u),events(t))
        self.assertEqual(t.chart.count(),u.chart.count())
        self.assertFalse(np.array_equal(Film(t,540).frame(.15),Film(u,540).frame(.15)))
        self.assertEqual(Film(u,540).frame(1.21).shape,(540,960,4))

    def test_short_segment_keeps_written_denominator(self):
        t=Timeline(parse("&inote_5=(120){16}1,2,3,4,5,6,7,8,E"),{"meter":{"1":2}})
        self.assertEqual(t.segment(.999),(1,8,16))

    def test_extreme_levels_and_fan(self):
        c=parse("&inote_5=(205){4}1w5[4:2],3/8,Ch[4:2],8h[4:1],,E")
        for x in (1,10):
            t=Timeline(c,{"tap_speed":x,"touch_speed":x,"slide_offset":.5})
            film=Film(t,540)
            for s in (-.21,0,.33,.89,1.23):
                self.assertTrue(film.frame(s).any())


class SoundTests(RenderTest):
    def test_primary_trigger_once(self):
        tl=Timeline(chart())
        ids=[i for i,name,gain,local in events(tl) if name=="answer"]
        self.assertEqual(len(set(ids)),len(ids))
        self.assertEqual(ids.count(0),1)
        # The hold releases on the same tick as the next tap.
        self.assertEqual(ids.count(57600),1)
        self.assertEqual(len(ids),len(tl.chart.events))

    def test_volume_and_partial_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"maidata.txt").write_text("&title=Sound\n&inote_5=(120){4}1/5,4b,B3,E")
            sounds=d/"sounds"
            sounds.mkdir()
            tone=local_sound(sounds/"tap_perfect.wav")
            p=resolve(d)
            self.assertEqual(report(p)["samples"],{"tap_perfect":"tap_perfect.wav"})
            pcm=render_wave(d,p.tl,"one.wav",p.samples)
            self.assertGreater(np.corrcoef(tone,pcm[:len(tone),0])[0,1],.99999)
            silent=render_wave(d,p.tl,"zero.wav",p.samples,0)
            self.assertEqual(np.max(np.abs(silent)),0.)
            self.assertEqual(resolve(d,discover=False).samples,{})
            with self.assertRaises(ValueError):resolve(d,sounds=d)
            with self.assertRaises(ValueError):resolve(d,hit_volume=2.1)

    def test_wave_slice(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            t=Timeline(chart())
            ref=render_wave(d,t,"full.wav")
            part=render_wave(d,t,"slice.wav",start=.41,duration=1.5)
            self.assertTrue(np.array_equal(ref[19680:19680+72000],part))

    def test_supplied_bank(self):
        files=bundled()
        self.assertEqual(set(GAINS)-set(files),set())
        self.assertEqual(files["touch_hold_riser"].name,"touch_Hold_riser.wav")
        for key in GAINS:
            path=files[key]
            with wave.open(str(path)) as src:
                self.assertEqual((src.getnchannels(),src.getsampwidth(),src.getframerate()),(2,2,48000))
                ref=np.frombuffer(src.readframes(src.getnframes()),"<i2").reshape(-1,2)
            x=sound(path)
            self.assertTrue(np.array_equal(x*32768,ref))
            self.assertTrue(.35<float(abs(x).max())<=1.)
        x=sound(files["answer"])
        self.assertGreater(float(np.std(x[:,0]-x[:,1])),.002)

    def test_source_folder_names_and_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            song=root/"[DX] a song's name"
            song.mkdir()
            (song/"maidata.txt").write_text("&shortid=11311\n&inote_5=(120){4}1,E")
            self.assertEqual(find(root,["011311"])["011311"],song)
            local_sound(root/"answer.wav")
            with zipfile.ZipFile(root/"song.zip","w") as z:
                z.write(song/"maidata.txt","nested/maidata.txt")
                z.write(root/"answer.wav","nested/sounds/answer.wav")
                z.writestr("nested/sounds/unknown.dll","ignored")
            with unpack(root/"song.zip") as path:
                samples=resolve(path).samples
                self.assertEqual(set(samples),{"answer"})
                self.assertEqual(len(list((path.parent/"sounds").iterdir())),1)
