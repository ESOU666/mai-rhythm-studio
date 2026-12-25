"""End-to-end regressions for the shipped native library and supplied pack."""
import hashlib
import json
from pathlib import Path
import random
import tempfile
import unittest
import zipfile

import numpy as np

from studio.effects import bundled, schedule, SR, audio_blocks
from studio.majdata import backend, Buffer, metrics, SlidePath
from studio.produce import resolve, report
from studio.simai import parse
from studio.stage import Stage, U
from studio.timing import Timeline
from studio.video import Film
from studio.wardrobe import Skin, DEFAULT, default_skin, missing
from fixtures import RenderTest

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/"studio/assets"
HAS_LOCAL_ASSETS=DEFAULT.is_dir() and (ASSETS/"SFX").is_dir()


def tl(notes,**options):
    return Timeline(parse("&title=fixture\n&inote_5=(120){4}"+notes+",E"),options)


class UpstreamTests(unittest.TestCase):
    def test_vendor_hashes(self):
        base=ROOT/"majdata/upstream"
        for name,digest in json.loads((base/"SOURCE.json").read_text())["sha256"].items():
            self.assertEqual(hashlib.sha256((base/name).read_bytes()).hexdigest(),digest,name)

    @unittest.skipUnless(HAS_LOCAL_ASSETS,"requires the original local skin and SFX pack")
    def test_local_asset_hashes(self):
        for name,digest in json.loads((ASSETS/"sha256.json").read_text()).items():
            self.assertEqual(hashlib.sha256((ASSETS/name).read_bytes()).hexdigest(),digest,name)

    def test_unity_motion(self):
        lib=backend()
        p=tl("1,2,3")
        self.assertEqual((p.tap_speed,p.touch_speed),(7.,7.))
        speed,duration,rate,*_=metrics(7,7)
        self.assertAlmostEqual(duration,p.touch_time,6)
        self.assertAlmostEqual(speed,11.654703,5)
        self.assertAlmostEqual(rate,.265,6)
        b=Buffer()
        for n in range(1,9):
            for h in range(0,76):
                delta=h/120
                lib.mp_tap(n,-delta,speed,rate,0.,0.,b)
                d=np.hypot(b[0],b[1])
                self.assertAlmostEqual(d,max(1.225,4.8-delta*speed),5)
                expected=min(1.,max(0.,(p.approach-delta)/(p.approach-p.flight)))
                self.assertAlmostEqual(b[2],expected,5)
        # A hold's head stops at the judgment ring, while the tail continues.
        lib.mp_hold(1,.35,.5,speed,rate,b)
        self.assertAlmostEqual(np.hypot(*b[:2])+(b[7]-1.4)/2,4.8,5)
        self.assertEqual(b[8],1.)

    def test_touch_fans_and_hold(self):
        lib=backend()
        b=Buffer()
        t=metrics(7,7)[1]
        for sensor,radius in ((0,4.),(9,2.2),(16,0.),(19,4.1),(30,3.1)):
            lib.mp_touch(sensor,-.9*t,0.,7,b)
            self.assertAlmostEqual(np.hypot(*b[:2]),radius,5)
            self.assertAlmostEqual(b[2],.5,5)
            self.assertAlmostEqual(np.hypot(*b[6:8]),.526,5)
            lib.mp_touch(sensor,-.05,0.,7,b)
            self.assertEqual(b[2],1.)
            self.assertTrue(.226<np.hypot(*b[6:8])<.526)
            lib.mp_touch(sensor,.5,2.,7,b)
            self.assertEqual((b[4],b[5]),(1.,.25))
            self.assertAlmostEqual(np.hypot(*b[6:8]),.226,5)

    def test_common_and_generated_tables(self):
        p=tl("1-5[4:2],1pp5[4:2],1w5[4:2],3pp6>7pp2[4:8]")
        line,loop,wifi,chain=map(SlidePath,p.chart.slides)
        self.assertTrue(line.predefined and loop.predefined and wifi.predefined)
        self.assertFalse(chain.predefined)
        self.assertEqual((len(line.arrows),len(loop.arrows)),(19,49))
        self.assertEqual(len(loop.areas),10)
        self.assertEqual([x[3] for x in line.areas],[4,7,12,16,19])
        speed=metrics(7,7)[0]
        # WifiDrop.Autoplay returns before HideBar until the first of its
        # four judge regions has been entered.
        self.assertEqual([wifi.frame(.5+t,speed,0)[1] for t in (.05,.19,.26,.46,.75,1)],[0,0,2,5,9,11])
        self.assertEqual(wifi.frame(.8,speed,0)[2],3)
        pose=line.frame(.25,speed,0)
        self.assertEqual(tuple(pose[:5]),(1.,0.,1.,.5,1.))
        self.assertEqual(line.frame(-.12,speed,0)[0],.5)
        self.assertEqual(line.frame(-.04,speed,0)[0],1.)
        self.assertEqual(line.frame(-.2,speed,.25)[0],0.)

    def test_seek_does_not_skip_an_area(self):
        s=tl("3pp6>7pp2[4:8]").chart.slides[0]
        p=SlidePath(s)
        speed=metrics(7,7)[0]
        times=[j/120 for j in range(-44,541)]
        def snapshot(t):
            b=p.frame(t,speed,0)
            return b[:8] if b[2] else b[:3]
        reference={t:snapshot(t) for t in times}
        random.Random(71).shuffle(times)
        for t in times:
            self.assertEqual(snapshot(t),reference[t])

    def test_end_on_exact_audio_frame(self):
        s=parse("&inote_5=(90){4}7-1[16:1],E").slides[0]
        p=SlidePath(s)
        b=p.frame(5/6,metrics(7,7)[0],0)
        self.assertEqual(b[1],len(p.arrows))
        self.assertEqual(b[2],0)

    def test_retimed_chain_remains_on_guide(self):
        p=SlidePath(tl("1-5[4:1]-3[4:2]").chart.slides[0])
        b=p.frame(1,metrics(7,7)[0],0)
        goal=Buffer()
        backend().mp_tap(5,0,metrics(7,7)[0],.265,0.,0.,goal)
        self.assertTrue(np.allclose(b[5:7],goal[:2],atol=1e-5))


class AssetTests(RenderTest):
    @unittest.skipUnless(HAS_LOCAL_ASSETS,"requires the original local skin and SFX pack")
    def test_default_pack_slots(self):
        skin=default_skin()
        self.assertEqual(skin.name,"default")
        self.assertEqual(len(skin.images),90)
        self.assertEqual(skin.images["tap"].width(),122)
        self.assertEqual(skin.images["star"].width(),139)
        self.assertEqual(skin.images["slide"].height(),94)
        self.assertEqual(skin.images["outline"].width(),980)
        self.assertAlmostEqual(skin.images["tap"].width()*U/100,54.1375)
        self.assertFalse(missing(tl("1/2,3x,4h[4:1],5b,Ch[4:1],4w8[4:2],E1f")))

    def test_user_archive_and_directory_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            chart=path/"maidata.txt"
            chart.write_text("&inote_5=(120){4}1,3/7,Ch[4:2],5b,1w5[4:1],E")
            packed=path/"Assets-StreamingAssets.zip"
            base=self.skin_dir.parents[1]
            with zipfile.ZipFile(packed,"w") as z:
                for folder in (self.skin_dir,self.sounds_dir):
                    for member in folder.rglob("*"):
                        if member.is_file():
                            z.write(member,"Project/Assets/StreamingAssets/"+member.relative_to(base).as_posix())
                z.writestr("../Skins/default/TapSkins/tap.png",b"bad")
                z.writestr("Project/Assets/StreamingAssets/unused.bin",b"ignored")
            project=resolve(chart)
            local=resolve(chart,skin=base)
            a,b=report(project),report(local)
            self.assertEqual(a["skin_overrides"],b["skin_overrides"])
            self.assertEqual(a["sound_sha256"],b["sound_sha256"])
            self.assertFalse(a["missing_skin_slots"])
            self.assertTrue(all(e.local for e in schedule(project.tl,project.samples)))
            self.assertTrue(np.array_equal(next(audio_blocks(project.tl,0,3,project.samples)),
                                           next(audio_blocks(local.tl,0,3,local.samples))))
            self.assertTrue(np.array_equal(Film(project.tl,540).frame(1.3),Film(local.tl,540).frame(1.3)))
            self.assertEqual(len(list(path.iterdir())),2)

    def test_missing_slot_fails_visibly(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"test.zip"
            with zipfile.ZipFile(file,"w") as z:
                z.write(self.skin_dir/"TapSkins/tap.png","TapSkins/tap.png")
            t=tl("1,3b")
            t.skin=Skin(file)
            self.assertEqual(missing(t),["tap_break"])
            with self.assertRaisesRegex(ValueError,"tap_break"):
                Stage(t)

    def test_exact_cue_slots(self):
        t=tl("1/5/A2,1b/5b,2x,Chf[4:1],8,1-5b[4:2]")
        scheduled=schedule(t)
        def keys(second):
            return sorted(c.key for c in scheduled if c.at==round(second*SR))
        self.assertEqual(keys(0),["answer","tap_perfect","touch"])
        self.assertEqual(keys(.5),["answer","break","break_tap"])
        self.assertEqual(keys(1),["answer","tap_ex"])
        self.assertEqual(keys(1.5),["answer","touch","touch_hold_riser"])
        self.assertEqual(keys(2),["answer","tap_perfect","touch_hanabi"])
        self.assertEqual(keys(3),["slide_break_start"])
        self.assertEqual(keys(4),["break","slide_break_slide"])
        self.assertEqual(next(c.until for c in scheduled if c.key=="touch_hold_riser"),2*SR)

    def test_no_answer_and_held_seek(self):
        a=tl("1,Ch[4:4],,1b,7",answer_volume=0.)
        dry=next(audio_blocks(a,0,3))
        self.assertTrue(np.array_equal(dry[SR:2*SR],next(audio_blocks(a,1,1))))
        self.assertTrue(all(c.gain==0 for c in schedule(a) if c.key=="answer"))
        self.assertTrue(any(c.gain>0 for c in schedule(a) if c.key=="break"))
        self.assertEqual(bundled()["tap_perfect"].name,"tap_perfect.wav")
