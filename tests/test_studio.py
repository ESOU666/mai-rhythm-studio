import subprocess
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

import imageio_ffmpeg as ff
import numpy as np
from PIL import Image

from fixtures import RenderTest
from studio.audio import write_audio
from studio.geometry import button, paths
from studio.package import unpack
from studio.produce import resolve, encode, still, export_analysis
from studio.simai import parse, read_text, duration, fields, levels, preferred_slot
from studio.timing import ROOT, Timeline, clock, note_value
from studio.video import Film, rate
from studio.stage import Stage, TAP_RADIUS


def test_chart(body, **kw):
    return parse("&title=Clock\n&inote_5="+body, **kw)


class TimingTests(RenderTest):
    def test_implicit_quarter_grid(self):
        text="&first=0.03\r\n&inote_5=(193),,,,\n{12}E2,E3,E4,E"
        implicit=parse(text)
        explicit=parse(text.replace("(193)","(193){4}"))
        self.assertEqual(implicit.events,explicit.events)
        self.assertEqual(implicit.warnings,[])
        self.assertEqual(implicit.events[0].beat,4)
        self.assertAlmostEqual(implicit.times[0],.03+240/193)
        self.assertAlmostEqual(implicit.times[1]-implicit.times[0],20/193)
        self.assertEqual(test_chart("(120)1,2,(60),{#0.25}3,4,E").times,[0,.5,2,2.25])
        with self.assertRaisesRegex(ValueError,"初始 BPM"):
            test_chart(",,,,{12}E2,E")

    def test_slots_and_variable_rate(self):
        s="\ufeff&first=1.125\n&inote_4=(120){4}15,(60),1,2,E\n&inote_5=(180){8}3,E"
        self.assertEqual(levels(fields(s)), [4,5])
        c=parse(s,4,shift=-.125)
        self.assertEqual(c.times,[1.,2.5,3.5])
        self.assertEqual(c.count()["total"],4)
        for t in (-4,.1,1.,1.499,1.5,1.501,10):
            self.assertAlmostEqual(c.sec(c.beat(t)),t)
        self.assertAlmostEqual(Timeline(c).current(1)[1],10)

    def test_cross_measure(self):
        t=Timeline(test_chart("(201){16}1,2,,3,,,,4,,,,,,,,,5,E"))
        self.assertEqual(t.segment(0),(1,1,16))
        self.assertEqual(t.segment(t.chart.sec(4))[0],2)
        self.assertEqual(rate(t.current(0)[1]),"201.0")
        self.assertEqual(rate(t.current(t.times[1])[1]),"100.5")
        self.assertEqual(note_value(t.points[2].unit)[0],"4")

    def test_strict_warnings(self):
        with self.assertRaises(ValueError):
            test_chart("(120){4}3/b,1,E")
        c=test_chart("(120){4}3/b,1,E",strict=False)
        self.assertTrue(c.warnings)
        with self.assertRaises(ValueError):
            test_chart("(120){4}9,E")

    def test_flags(self):
        c=test_chart("(150){8}3hbx[4:1],A3/E8f,Cfh[#1],4x-8b[8:1]*-2[4:1],1?-4[8:1],E")
        self.assertEqual(c.count(),dict(tap=1,hold=1,touch=2,slide=2,brk=2,total=8))
        self.assertEqual(len(c.events),4)
        self.assertTrue(c.events[1].hits[-1].fire)
        self.assertTrue(c.events[3].hits[0].star)
        self.assertFalse(c.slides[-1].star)
        # At 150 BPM the fifth eighth starts at 0.8, then waits 0.4 and travels 0.2.
        self.assertAlmostEqual(c.last_sound,1.4)

    def test_durations(self):
        self.assertEqual(duration("1.25##0.8",120),(1.25,.8))
        self.assertEqual(duration("1.25##150#8:3",120),(1.25,.6))
        self.assertEqual(duration("0##8:1",120),(0.,.25))
        self.assertEqual(duration("160#1.4",150),(.375,1.4))
        c=test_chart("(150){#0.20}1,2,{8}3,4,E")
        self.assertEqual(c.times,[0,.2,.4,.6])

    def test_no_drift(self):
        c=test_chart("(201){24}"+"1,"*2401+"E")
        self.assertAlmostEqual(c.times[-1],24000/201,12)
        self.assertAlmostEqual(Timeline(c).current(c.times[2333])[1],301.5,7)

    def test_sweeps(self):
        c=test_chart("(201){16}1,2,3,4,1/5,,4"+chr(96)+"7,3,E")
        t=Timeline(c)
        self.assertEqual(t.points[5].ids,(6,7))
        self.assertEqual([p.small for p in t.points[:5]],[False,True,True,True,False])
        t=Timeline(c,{"auto_sweep":False,"split":[7]})
        self.assertEqual(len(t.points),8)
        self.assertFalse(any(p.small for p in t.points))
        with self.assertRaises(ValueError):
            Timeline(c,{"merge":[[1,10]]})

    def test_meters(self):
        t=Timeline(test_chart("(230){8}"+"1,"*40+"E"),{"meter":{"1-2":7,"3":6},"segments":3})
        self.assertEqual(t.bars,[0,7,14,20])
        self.assertEqual(t.segment(t.chart.sec(6.75)),(1,8,8))
        self.assertEqual(clock(159.9999),"2:40.000")

    def test_all_paths(self):
        for op in ("-","<",">","^","V3","v","s","z","p","pp","q","qq","w"):
            target=4 if op in ("^","v") else 5
            s=test_chart("(180){4}1"+op+str(target)+"[4:1],E").slides[0]
            curves=paths(s)
            self.assertEqual(len(curves),3 if op=="w" else 1)
            for c in curves:
                self.assertLess(abs(c.position(0)-button(1)),1e-7)
                self.assertLessEqual(abs(c.position(.65)),1.00001)
                self.assertTrue(all(x<y for x,y in zip(c.times,c.times[1:])))
            self.assertLess(abs(curves[len(curves)//2].position(1)-button(target)),1e-7)
        # The upstream simai translator rejects opposite short arcs and v.
        for op in ("^","v"):
            with self.assertRaisesRegex(ValueError,"MajdataPlay"):
                paths(test_chart("(180){4}1"+op+"5[4:1],E").slides[0])

    def test_chain_at_constant_distance(self):
        s=test_chart("(120){4}1-5-3[4:3],1-5[4:1]-3[4:2],E").slides
        self.assertEqual([v.duration for v in s],[1.5,1.5])
        self.assertLess(abs(paths(s[1])[0].position(1/3)-button(5)),1e-7)
        self.assertLess(abs(paths(s[0])[0].position(2/(2+2**.5))-button(5)),1e-7)

    def test_note_size_and_spacing(self):
        t=Timeline(test_chart("(201){16}1,2,3,E"))
        stage=Stage(t)
        self.assertAlmostEqual(stage.state(0)[1],1.)
        self.assertAlmostEqual(stage.state(stage.travel)[1],1.225/4.8)
        self.assertEqual(stage.images["tap"].width(),122)
        self.assertAlmostEqual(stage.state(.27)[0]*2*TAP_RADIUS,122*213/480)
        self.assertEqual(t.lane_x(1,1),300)
        self.assertAlmostEqual(t.lane_x(1.5,1),780.)
        frame=Film(t).frame(0)
        # Green at y=960 has a gap at the black strike ring. Test the white outlines.
        self.assertTrue(np.max(frame[955:965,254:257,:3])>225)

    def test_analysis_fixture(self):
        c=parse(read_text(ROOT/"examples"/"And-Revive"/"maidata.txt"))
        self.assertEqual(c.count()["total"],1124)
        self.assertEqual(len(c.tempos),23)
        self.assertEqual(len(c.events),834)


class PackagingTests(RenderTest):
    def test_song_tail_and_two_audio_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"maidata.txt").write_text("&title=Tail\n&inote_5=(240){4}1,2,3,4,E")
            (d/"marks.json").write_text('{"intro":0.25,"outro":0,"tail_bars":0}')
            tone=(np.sin(np.arange(96000)*2*np.pi*523/48000)*7000).astype("<i2")
            with wave.open(str(d/"track.wav"),"wb") as w:
                w.setparams((1,2,48000,0,"NONE","not compressed"))
                w.writeframes(tone.tobytes())
            project=resolve(d)
            self.assertAlmostEqual(project.tl.end,1.)
            self.assertAlmostEqual(project.tl.film_end,2.)
            self.assertAlmostEqual(project.track_seconds,2.)
            out=d/"with-tail.mp4"
            movie=encode(project,out,fps=60,height=540)
            self.assertEqual(movie["frames"],135)
            def audio(i):
                pcm=subprocess.check_output([ff.get_ffmpeg_exe(),"-v","error","-i",str(out),
                    "-map",f"0:a:{i}","-ar","48000","-ac","1","-f","f32le","-"])
                return np.frombuffer(pcm,dtype="<f4")
            mixed,clean=audio(0),audio(1)
            self.assertLess(np.abs(clean[:11000]).max(),.001)
            self.assertGreater(np.corrcoef(clean[12000:108000],tone)[0,1],.999)
            self.assertGreater(np.abs(clean[99000:107500]).max(),.1)
            self.assertGreater(np.std(mixed-clean),.004)

    def test_zip_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            z=Path(d)/"sample.zip"
            with zipfile.ZipFile(z,"w") as a:
                a.writestr("song/maidata.txt","&inote_5=(120){4}1,E")
                a.writestr("song/bg.png",b"abc")
                a.writestr("../../not-a-file.bin",b"payload")
                a.writestr("extra/marks.json","bad")
            with unpack(z) as f:
                self.assertEqual(resolve(f).tl.chart.count()["total"],1)
                self.assertEqual({k.name for k in f.parent.iterdir()},{"maidata.txt","bg.png"})
            self.assertFalse(f.exists())

    def test_ambiguous_zip(self):
        with tempfile.TemporaryDirectory() as d:
            z=Path(d)/"multi.zip"
            with zipfile.ZipFile(z,"w") as a:
                for k in ["one","two"]:
                    a.writestr(k+"/maidata.txt","unneeded")
            with self.assertRaises(ValueError):
                with unpack(z): pass

    def test_adx_song_and_slot(self):
        with tempfile.TemporaryDirectory() as d:
            z=Path(d)/"renamed.ADX"
            for key,slot in [("834",5),("011663",6),("11663",6),("42",5)]:
                with zipfile.ZipFile(z,"w") as a:
                    a.writestr("version/song/maidata.txt",
                               f"&shortid={key}\n&inote_5=(120){{4}}1,E\n&inote_6=(120){{4}}2,3,E")
                    a.writestr("version/song/bg.png",b"cover")
                    a.writestr("version/song/track.mp3",b"track")
                    a.writestr("version/song/unrelated.exe",b"ignore")
                with unpack(z) as f:
                    self.assertEqual(preferred_slot(fields(read_text(f))),slot)
                    self.assertEqual({x.name for x in f.parent.iterdir()},{"maidata.txt","bg.png","track.mp3"})
                self.assertFalse(f.exists())
        self.assertEqual(preferred_slot({"shortid":"11663","inote_5":"1,E","inote_6":"E"}),5)
        self.assertEqual(preferred_slot({"inote_4":"1,E"}),4)
        with self.assertRaises(ValueError):
            preferred_slot({"inote_6":"E"})

    def test_real_encoding_with_local_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            track=d/"track.wav"
            source=d/"maidata.txt"
            source.write_text("&title=Timing\n&first=0.2\n&inote_5=(120){8}1,2,3,4,5,6,7,8,E")
            job=resolve(d)
            write_audio(track,job.tl,0,3,"answer")
            with wave.open(str(track)) as w:
                silent=w.readframes(9600)
                self.assertFalse(any(silent))
                self.assertTrue(any(w.readframes(300)))
            Image.new("RGB",(256,256),(50,177,222)).save(d/"bg.jpg")
            subprocess.run([ff.get_ffmpeg_exe(),"-v","error","-f","lavfi","-i",
                "testsrc2=size=512x360:rate=30:duration=2","-c:v","libx264",str(d/"chart.mp4")],check=True)
            job=resolve(d)
            self.assertEqual(job.voice(),"mix")
            still(job,.3,d/"frame.jpg",720)
            export_analysis(job,d/"data")
            out=encode(job,d/"out.mp4",fps=30,height=540,start=.2,duration=.8)
            self.assertEqual(out["frames"],24)
            with self.assertRaises(FileExistsError):
                encode(job,d/"out.mp4",fps=30,height=540,start=.2,duration=.8)
            with self.assertRaises(FileExistsError):
                export_analysis(job,d/"data")
            img=ff.read_frames(str(d/"out.mp4"),pix_fmt="rgb24")
            video=next(img)
            self.assertEqual(video["size"],(960,540))
            self.assertEqual(video["audio_codec"],"aac")
            a=np.frombuffer(next(img),dtype="uint8").reshape((540,960,3))
            self.assertTrue(a[100:320,55:292,:].std()>40)
            self.assertTrue(np.allclose(a[89,805],[50,177,222],atol=7))
            img.close()


if __name__=="__main__":
    unittest.main()
