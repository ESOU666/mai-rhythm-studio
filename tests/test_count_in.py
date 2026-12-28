"""Opening clicks use the source chart's sample clock, even during a pre-roll."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import wave
from zipfile import ZipFile

import numpy as np
from PIL import Image

from checks import audio
from fixtures import RenderTest
from studio.draw import Drawing
from studio.effects import schedule, SR
from studio.live import loop_pcm, Monitor, pcm
from studio.produce import encode, export_analysis, report, resolve
from studio.video import Film, PANEL_X, STATS_LEFT, STATS_RIGHT


class CountInTests(RenderTest):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.bank=self.root/"sounds"
        self.bank.mkdir()
        self.click=self.bank/"answer_clock.wav"
        self.wav(self.click,SR//50,1400)
        self.wav(self.bank/"tap.wav",SR//50,470)
        self.wav(self.root/"track.wav",3*SR,330)

    @staticmethod
    def wav(path,n,hz):
        tone=np.cos(np.arange(n)*2*np.pi*hz/SR)*9000
        with wave.open(str(path),"wb") as w:
            w.setparams((2,2,SR,0,"NONE","not compressed"))
            w.writeframes(np.column_stack([tone,tone]).astype("<i2").tobytes())

    def song(self,notes="(120){4},,,,1,2,E",header="",mode="answer",**kwargs):
        (self.root/"maidata.txt").write_text(header+"\n&inote_5="+notes)
        return resolve(self.root,mode=mode,**kwargs)

    def test_count_precedence_and_subdivision(self):
        for field,meter,count,source in [
            ("3",7,3,"clock_count"),("+0006 || intro",None,6,"clock_count"),
            ("0",3,0,"clock_count"),("oops",3,3,"meter"),("",7,7,"meter"),
            ("-1",None,4,"default"),("999999",None,4,"default"),("",3.5,4,"default")]:
            with self.subTest(field=field,meter=meter):
                p=self.song("(120){16},,,,1,2,E","&clock_count="+field,
                            settings={"meter":{"1":meter}} if meter else {})
                self.assertEqual((p.tl.clock_count,p.tl.clock_source),(count,source))
                self.assertEqual(len(p.tl.clock_times),count)
        p=self.song(header="&clock_count=3",settings={"clock_count":6},clock_count=5)
        self.assertEqual((p.tl.clock_count,p.tl.clock_source),(5,"manual"))
        for count in (1.5,True,-1,65):
            with self.assertRaises(ValueError):self.song(clock_count=count)

    def test_tempo_at_first_note_not_metadata_or_display(self):
        p=self.song("(30){4},(180)1,2,E","&wholebpm=200\n&clock_count=3",settings={"display_bpm":240})
        self.assertEqual(p.tl.clock_bpm,180)
        np.testing.assert_allclose(p.tl.clock_times,[0,1/3,2/3])
        self.assertEqual(p.tl.first_note,2)
        p=self.song("(120){4}1?-5[4:1],,,,2,3,E")
        self.assertEqual(p.tl.clock_times,(-2,-1.5,-1,-.5))

    def test_exact_fit_and_early_chart_keeps_first_note(self):
        p=self.song()
        self.assertEqual(p.tl.clock_times,(0,.5,1,1.5))
        self.assertEqual(p.tl.film_start,0)
        p=self.song("(120){4}1,2,E","&clock_count=3\n&first=-0.25")
        self.assertEqual(p.tl.clock_times,(-1.75,-1.25,-.75))
        self.assertEqual((p.tl.origin,p.tl.first_note,p.tl.film_start),(-.25,-.25,-1.75))
        self.assertEqual(p.tl.pre_roll,1.5)
        p=self.song(count_in="before",settings={"intro":3})
        self.assertEqual(p.tl.film_start,-3)
        self.assertEqual(p.tl.clock_times,(-2,-1.5,-1,-.5))

    def test_no_dead_air_when_silent_or_missing(self):
        for options in ({"mode":"track"},{"count_in":"off"},{"hit_volume":0},
                        {"settings":{"answer_volume":0}},{"clock_count":0}):
            p=self.song("(120){4}1,2,E",**options)
            self.assertEqual((p.tl.clock_times,p.tl.film_start,p.tl.pre_roll),((),0,0))
        self.click.unlink()
        p=self.song(count_in="before")
        self.assertEqual((p.tl.clock_times,p.tl.film_start),((),0))
        self.assertFalse(report(p)["missing_sound_slots"])

    def test_archive_alias_and_report(self):
        bank=self.root/"bank.zip"
        with ZipFile(bank,"w") as z:
            z.write(self.click,"SFX/clock.wav")
            z.write(self.bank/"tap.wav","SFX/tap.wav")
        p=self.song(sounds=bank,clock_count=3,count_in="before",export_speed=.75)
        export_analysis(p,self.root/"data")
        info=json.loads((self.root/"data/analysis.json").read_text())
        self.assertEqual(info["cue_counts"]["clock"],3)
        self.assertEqual(info["intro_seconds"],2)
        with (self.root/"data/sounds.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual([int(r["film_sample"]) for r in rows[:3]],[0,32000,64000])
        self.assertEqual(int(rows[3]["track_sample"]),2*SR)
        self.assertTrue(next(pcm(p,-1.5,0,.75)).any())

    def test_speed_scales_spacing_only(self):
        p=self.song("(201){4}1,2,E","&clock_count=6")
        t=p.tl
        self.assertEqual(len(schedule(t,p.samples,include_clock=False)),2)
        for rate in (.25,.73,1,1.5,4):
            sound=np.hstack(list(pcm(p,-t.pre_roll,.1,rate)))[0]
            active=np.flatnonzero(abs(sound)>.01)
            attacks=np.split(active,np.flatnonzero(np.diff(active)>10)+1)
            self.assertEqual(len(attacks),7)
            for i,a in enumerate(attacks):
                self.assertAlmostEqual(a[0],i*60*SR/201/rate,delta=4)
                self.assertEqual(a[-1]-a[0]+1,SR//50)

    def test_practice_never_repeats_clocks(self):
        p=self.song()
        m=Monitor(p)
        self.addCleanup(m.close)
        for op in ("play","excerpt","loop","play"):
            block=m.request(f"{op} 0 0.25 1"+(" 0" if op=="loop" else ""))
            self.assertEqual(np.frombuffer(block,"<f4").any(),op=="play")
        self.assertFalse(next(loop_pcm(p,0,.1,1,0)).any())
        with self.assertRaises(ValueError):next(pcm(p,-1,.1,1))
        p=self.song(mode="study")
        self.assertFalse(next(loop_pcm(p,0,.1,1,0)).any())

    def test_encoded_mix_clean_track_and_excerpt(self):
        p=self.song("(120){4}1,2,E","&clock_count=3",mode="mix",export_speed=1.5)
        dest=self.root/"start.mp4"
        result=encode(p,dest,30,540,duration=1.8)
        self.assertEqual((result["start"],result["frames"]),(-1.5,36))
        mix,clean=audio(dest,0),audio(dest,1)
        for i in (0,16000,32000):
            self.assertGreater(abs(mix[i:i+900]).max(),.05)
        self.assertLess(abs(clean[:SR-3000]).max(),.001)
        self.assertGreater(abs(clean[SR+2000:SR+5000]).max(),.02)
        dest=self.root/"excerpt.mp4"
        encode(self.song(),dest,30,540,start=0,duration=.7)
        self.assertEqual(abs(audio(dest,0)).max(),0)

    def test_opening_reuses_song_and_score_without_changing_level(self):
        Image.new("RGB",(160,160),(19,245,81)).save(self.root/"bg.png")
        for layout,level in (("rhythm","14+"),("focus","14.9")):
            header=f"&title=Test title\n&artist=Composer\n&des_5=Author\n&lv_5={level}"
            p=self.song("(120){4},,,,1b,2,E",header,layout=layout)
            f=p.film(540)
            plain=self.song("(120){4},,,,1b,2,E",header,layout=layout,count_in="off").film(540)
            labels=[]
            draw_text=Drawing.text
            def record(g,x,y,value,*args,**kwargs):
                labels.append(str(value))
                return draw_text(g,x,y,value,*args,**kwargs)
            with patch.object(Drawing,"text",record):
                opening=f.frame(0).copy()
                for label in ("Test title","Author","Composer","120",level,"SSS+容错"):
                    self.assertIn(label,labels)
                self.assertNotIn("TOTAL NOTES",labels)
            self.assertEqual(f.tl.info["level"],level)
            x,y=(210,150) if layout=="rhythm" else (268,171)
            self.assertGreater(int(opening[y,x,1]),230)
            if layout=="rhythm":
                left,right=STATS_LEFT//2,STATS_RIGHT//2
                end=f.frame(f.tl.end-.01)
                np.testing.assert_array_equal(opening[49:177,left:right],end[49:177,left:right])
                np.testing.assert_array_equal(opening[:,PANEL_X//2:],plain.frame(0)[:,PANEL_X//2:])
            self.assertEqual(f.opening.opacity(f.stage.first_visible,f.stage),0)
            self.assertGreater(f.opening.opacity(f.stage.first_visible),0)
            for t in (2,2.1,f.tl.end-.03):
                np.testing.assert_array_equal(f.frame(t),plain.frame(t))
            np.testing.assert_array_equal(f.frame(0),opening)

    def test_centre_clears_before_touch_slide_and_locked_speed(self):
        p=self.song("(120){8},,,,,,,,1,C,3,E",scales={"touch_speed":2})
        f=p.film(540)
        self.assertAlmostEqual(f.stage.first_visible,2.25-f.stage.touch_time)
        self.assertEqual(f.opening.opacity(f.stage.first_visible,f.stage),0)
        f.stage.set_note_rate(2.)
        self.assertLess(f.stage.first_visible,0)
        self.assertEqual(f.opening.opacity(0,f.stage),0)
        self.assertEqual(f.opening.opacity(0),1)
        p=self.song("(120){4}1?-5[4:1],,,,2,3,E")
        f=p.film(540)
        f.stage.set_slide_delay(-1)
        self.assertAlmostEqual(f.stage.first_visible,-f.stage.slide_lead)
        self.assertEqual(f.opening.opacity(-2,f.stage),1)
        self.assertEqual(f.opening.opacity(f.stage.first_visible,f.stage),0)
        f.stage.set_slide_delay(1)
        self.assertEqual(f.opening.opacity(-.4,f.stage),1)

    def test_practice_frames_and_export_at_track_zero(self):
        p=self.song()
        monitor=Monitor(p)
        self.addCleanup(monitor.close)
        normal=bytes(monitor.request("frame 0 540 1 0 v=0"))
        clip=bytes(monitor.request("cutframe 0 540 1 0 v=0"))
        self.assertNotEqual(normal,clip)
        self.assertEqual(normal,bytes(monitor.request("frame 0 540 1 0 v=0")))
        checked=[]
        class Compared(Film):
            def frame(inner,t):
                result=super().frame(t)
                checked.append(result.tobytes())
                return result
        for start,expected in ((None,normal),(0,clip)):
            encode(p,self.root/f"part-{start}.mp4",30,540,start=start,duration=.03,film_factory=Compared)
            self.assertEqual(checked.pop(),expected)

    def test_still_playfield_is_reused_only_while_stationary(self):
        for layout in ("rhythm","focus"):
            p=self.song(layout=layout)
            f=p.film(540)
            with patch.object(f.stage,"render_notes",wraps=f.stage.render_notes) as draw:
                first=f.frame(0).copy()
                later=f.frame(.25).copy()
                self.assertEqual(draw.call_count,1)
                self.assertIsNotNone(f.stage.still)
                self.assertFalse(np.shares_memory(f.stage.still[-1],f.g.data))
                self.assertFalse(np.array_equal(first,later))
                f.frame(f.stage.first_visible-.04)
                self.assertIsNone(f.stage.still)
                self.assertEqual(draw.call_count,2)
                f.frame(2.02)
                self.assertIsNone(f.stage.still)
                f.frame(p.tl.chart.last_sound+.65)
                f.frame(p.tl.chart.last_sound+.70)
                self.assertEqual(draw.call_count,4)
                np.testing.assert_array_equal(first,f.frame(0))
                f.stage.discard_rasters()
                self.assertIsNone(f.stage.still)
                f.stage.set_note_rate(4)
                f.frame(0)
                self.assertIsNone(f.stage.still)

    def test_extra_worker_has_identical_opening_without_loading_audio(self):
        p=self.song("(120){4}1,2,E","&clock_count=3",skin=self.skin_dir)
        monitor=Monitor(p)
        self.addCleanup(monitor.close)
        commands=["frame -1.5 540 1 0 v=0","cutframe 0 540 1 0 v=0"]
        env={**os.environ,"MAI_PREVIEW_SOURCE":str(p.path),"MAI_PREVIEW_SECONDS":"0",
             "MAI_PREVIEW_DIGEST":p.tl.digest,"MAI_PREVIEW_CLOCK":"1"}
        env.pop("MAI_PREVIEW_SHM",None)
        worker=subprocess.run([sys.executable,Path(__file__).resolve().parents[1]/"make.py",p.path,
                   "--live","--skin",self.skin_dir,"--sounds",self.root/"no-bank","--mode","answer"],
                   input=("\n".join(commands)+"\nquit\n").encode(),capture_output=True,check=True,env=env)
        n=540*960*4
        self.assertEqual(len(worker.stdout),len(commands)*(4+n))
        for i,cmd in enumerate(commands):
            start=i*(4+n)+4
            self.assertTrue(worker.stdout[start:start+n]==bytes(monitor.request(cmd)))
