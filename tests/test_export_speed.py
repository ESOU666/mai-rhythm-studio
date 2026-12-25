"""Independent timing / audio checks for speed baked into an exported movie."""
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import io
from contextlib import redirect_stderr
import subprocess
import time
import unittest
import wave

import imageio_ffmpeg
import numpy as np

from fixtures import RenderTest
from studio.effects import SR, audio_blocks
from studio.produce import resolve, encode, export_analysis, report, MIX_GAIN
from studio.video import Film
from studio.tempo import stretch, validate_speed
from checks import audio as read
from make import timestamp, parser, run


class ExportSpeed(RenderTest):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"maidata.txt").write_text("&title=Speed\n&inote_5=(120){4},1,2x,3b,E")
        samples=np.arange(2*SR)
        tone=np.sin(samples*(2*np.pi*440/SR))*.16
        with wave.open(str(self.root/"track.wav"),"wb") as w:
            w.setparams((1,2,SR,0,"NONE","not compressed"))
            w.writeframes((tone*32767).astype('<i2').tobytes())

    def job(self,rate):
        return resolve(self.root,settings={"intro":.25,"outro":0,"tail_bars":0},export_speed=rate)

    def test_speed_limits_and_default(self):
        for invalid in (0,-1,4.01,.249,float("nan"),float("inf")):
            with self.assertRaises(ValueError):validate_speed(invalid)
        self.assertEqual(resolve(self.root).export_speed,1.)
        self.assertEqual(validate_speed(.25),.25)
        self.assertEqual(validate_speed(4),4)

    def test_endpoints(self):
        self.assertAlmostEqual(timestamp("01:02.345"),62.345)
        self.assertAlmostEqual(timestamp("1：02,345"),62.345)
        self.assertEqual(timestamp("75.25"),75.25)
        for value in ("2:60","1:","NaN","3:99.1","xx"):
            with self.assertRaises(ValueError):
                timestamp(value)
        for start,stop in [("0:01","0:01"),("0.4","0.2"),("0","02:15")]:
            with redirect_stderr(io.StringIO()),self.assertRaises(ValueError):
                run(parser().parse_args([str(self.root),"--start",start,"--end",stop,"--info"]))

    def test_note_at_cut_is_silent(self):
        p=resolve(self.root,mode="answer",export_speed=.83)
        dest=self.root/"cut.mp4"
        result=encode(p,dest,30,540,start=.3,duration=.2)
        self.assertEqual(result["frames"],8)
        self.assertEqual(float(np.abs(read(dest,0)).max()),0.)
        second=self.root/"next.mp4"
        encode(p,second,30,540,start=.5,duration=.2)
        self.assertGreater(float(np.abs(read(second,0)).max()),.01)

    def test_slow_render_still_samples_every_frame(self):
        times=[]
        class SlowFilm(Film):
            def frame(self,t):
                if len(times)==4:
                    time.sleep(.05)  # Six refresh intervals on a 120 Hz display.
                times.append(t)
                return super().frame(t)

        project=self.job(1.)
        result=encode(project,self.root/"dense.mp4",120,540,start=.4,duration=.15,
                      film_factory=SlowFilm)
        self.assertEqual(result["frames"],18)
        np.testing.assert_allclose(times,project.tl.origin+.4+np.arange(18)/120,
                                   rtol=0,atol=1e-10)

    def test_report_and_hit_offsets(self):
        p=self.job(.8)
        export_analysis(p,self.root/"data")
        with (self.root/"data/sounds.csv").open(encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        with (self.root/"data/events.csv").open(encoding="utf-8-sig") as f:
            hits=list(csv.DictReader(f))
        self.assertEqual(float(hits[0]["track_second"]),.5)
        self.assertEqual(float(hits[0]["film_second"]),.9375)
        self.assertEqual(int(rows[0]["film_sample"]),45000)
        self.assertEqual(report(p)["film_seconds"],2.8125)
        self.assertEqual((p.tl.tap_speed,p.tl.touch_speed),(7.,7.))
        self.assertEqual(p.tl.speed,960.)

    def test_pitch_and_dual_track(self):
        for rate in (.75,1.25):
            with self.subTest(rate=rate):
                p=self.job(rate)
                movie=self.root/(str(rate)+".mp4")
                result=encode(p,movie,30,540)
                self.assertEqual(result["frames"],round(2.25*30/rate))
                self.assertEqual(result["export_speed"],rate)
                seconds=result['seconds']
                mix,clean=(read(movie,i) for i in (0,1))
                self.assertEqual(len(mix),len(clean))
                self.assertLess(abs(seconds-len(mix)/SR),.025)
                leading=round(.25*SR/rate)
                self.assertLess(np.std(clean[:leading-2200]),.001)
                data=clean[leading+4000:leading+4000+SR,0]
                freq=np.argmax(abs(np.fft.rfft(data*np.hanning(len(data)))))
                self.assertLessEqual(abs(freq-440),1)
                reference=np.vstack(list(audio_blocks(p.tl,-.25,seconds,p.samples,MIX_GAIN,rate)))
                heard=(mix-clean)[:len(reference)]
                self.assertGreater(np.corrcoef(heard.ravel(),reference.ravel())[0,1],.97)
                self.assertLess(np.max(abs(mix)),1.)

    def test_transient_alignment_at_nonstandard_rates(self):
        data=np.random.default_rng(8).normal(0,.001,(SR*3,2)).astype("f")
        burst=np.random.default_rng(9).normal(0,.3,(512,2)).astype("f")*np.exp(-np.arange(512)[:,None]/50)
        attacks=[int(SR*t) for t in (.45,1.42,2.58)]
        for a in attacks:data[a:a+len(burst)]+=burst
        for speed in (.25,.5,.83,1.37,2.,4.):
            out=np.empty((round(len(data)/speed),2),'f')
            stretch(data,0,out,speed)
            self.assertTrue(np.isfinite(out).all())
            for a in attacks:
                at=round(a/speed)
                region=np.abs(out[at-2400:at+2400]).max(1)
                self.assertGreater(region.max(),.009)
                self.assertLess(abs(region.argmax()-2400),.016*SR,(speed,a))

    def test_external_preview_and_seek(self):
        # A hard cut after one source second should land at frame 30 after
        # seeking 250 ms into the chart and playing at 0.75x.
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-f","lavfi","-i",
                       "color=black:s=128x128:r=30:d=1[b];color=white:s=128x128:r=30:d=1[w];[b][w]concat=n=2:v=1:a=0",
                       str(self.root/"chart.mp4")],check=True)
        p=self.job(.75)
        movie=self.root/"output.mp4"
        result=encode(p,movie,30,540,start=.25,duration=1.125)
        self.assertEqual(result["frames"],45)
        pixels=subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error",
            "-i",str(movie),"-vf","crop=10:10:166:216,extractplanes=y","-f","rawvideo","-"])
        light=np.frombuffer(pixels,'u1').reshape(-1,100).mean(1)
        self.assertLessEqual(abs(np.argmax(light>128)-30),1)


if __name__=="__main__":
    unittest.main()
