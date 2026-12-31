"""Score, filter and sample-clock checks for practice mode."""
import io
import mmap
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest.mock import patch
import wave

import numpy as np
import skia as sk

from fixtures import RenderTest
from studio import live, skin
from studio.live import Monitor, loop_pcm, pcm, serve
from studio.notes import ALL, BREAK, EFFECTS, GUIDES, HOLD, SLIDE, TAP, TOUCH, category, score_details
from studio.produce import resolve, report
from studio.simai import parse


class PracticeTests(RenderTest):
    def setUp(self):
        work=TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.song=Path(work.name)
        (self.song/"maidata.txt").write_text(
            "&inote_5=(120){4},,1/2b/3h[4:2]/C/5-7[4:1],,,,1-5[4:1]b,,Ch[4:1],,4,E")
        rng=np.random.default_rng(47)
        with wave.open(str(self.song/"track.wav"),"wb") as out:
            out.setparams((2,2,48000,0,"NONE","not compressed"))
            out.writeframes(rng.integers(-4000,4000,size=(7*48000,2),dtype="<i2").tobytes())

    def test_score_budget_and_boundary(self):
        d=score_details(dict(tap=1100,hold=40,slide=70,touch=90,brk=100))
        self.assertAlmostEqual(d["tap_great"],20/1980)
        self.assertEqual(d["break_50"],.0025)
        self.assertEqual(d["break_50"]*2,d["break_100"])
        self.assertEqual((d["sss_plus"],d["whole_greats"]),(49.5,49))
        for w,limit in ((39,0),(40,1),(79,1),(80,2)):
            d=score_details(dict(tap=w-5,hold=0,slide=0,touch=0,brk=1))
            self.assertEqual(d["whole_greats"],limit)
        bare=score_details(parse("&inote_5=(150){4}1,2,E").count())
        self.assertIsNone(bare["sss_plus"])
        self.assertIsNone(bare["break_50"])

    def test_head_path_and_break_classification(self):
        chart=resolve(self.song).tl.chart
        self.assertEqual([category(h) for h in chart.events[0].hits],[TAP,BREAK,HOLD,TOUCH,TAP])
        self.assertEqual(chart.count(),dict(tap=4,hold=2,slide=1,touch=1,brk=2,total=10))
        self.assertTrue(chart.slides[-1].brk)
        self.assertEqual(category(chart.events[-2].hits[0]),HOLD)

    def test_filtered_frame_switches_in_place_in_both_layouts(self):
        for layout in ("rhythm","focus"):
            p=resolve(self.song,layout=layout)
            m=Monitor(p)
            self.addCleanup(m.close)
            def frame(t,mask):
                return bytes(m.request(f"frame {t} 540 0.75 -1 v={mask}"))
            before=report(p)
            normal=frame(.85,0)
            stage=m.scenes[540].stage
            for kind in (TAP,HOLD,TOUCH,BREAK,SLIDE,GUIDES):
                self.assertNotEqual(normal,frame(.85,kind),(layout,kind))
                self.assertEqual(normal,frame(.85,0))
            self.assertNotEqual(frame(1.04,0),frame(1.04,EFFECTS))
            self.assertNotEqual(frame(3.62,0),frame(3.62,BREAK))
            self.assertEqual(frame(3.62,0),frame(3.62,SLIDE))
            self.assertIs(m.scenes[540].stage,stage)
            self.assertEqual(report(p),before)
            with self.assertRaises(ValueError):
                frame(1,ALL+1)
            filtered=resolve(self.song,layout=layout,hide=("TaP","slide","effects"))
            exported=filtered.film(540,note_rate=.75)
            exported.stage.set_slide_delay(-1)
            for t in (.88,1.04,1.69,3.68,4.3):
                self.assertEqual(frame(t,TAP|SLIDE|EFFECTS),exported.frame(t).tobytes())
            np.testing.assert_array_equal(next(pcm(p,.5,2.,.75)),next(pcm(filtered,.5,2.,.75)))
        with self.assertRaises(ValueError):
            resolve(self.song,hide=("unknown",))

    def test_pink_star_heads_only_before_hit_in_both_layouts(self):
        (self.song/"maidata.txt").write_text(
            "&inote_5=(120){4},,1-5[4:1],,,,2x-5[4:1]*-7[4:1],,,,3w7[4:1],,,,"
            "4-8[4:1]/6,,,,5b-1[4:1],,,,1@-5[4:1],,,,3$$,,,,2?-6[4:1],,,,1,E")
        for layout in ("rhythm","focus"):
            p=resolve(self.song,layout=layout)
            m=Monitor(p)
            self.addCleanup(m.close)
            export=resolve(self.song,layout=layout,pink_star_heads=True,
                           keep_note_speed=True,export_speed=.75).film(540)
            def frame(t,pink,mask=0):
                return bytes(m.request(f"frame {t} 540 .75 0 v={mask} pink={pink}"))
            with patch.object(skin,"pink_star",wraps=skin.pink_star) as recolor:
                for t in (.85,2.85,4.85):
                    normal=frame(t,0)
                    pink=frame(t,1)
                    self.assertNotEqual(pink,normal)
                    self.assertEqual(pink,export.frame(t).tobytes())
                    self.assertEqual(frame(t,0),normal)
                    self.assertEqual(frame(t,0,TAP),frame(t,1,TAP))
                    self.assertNotEqual(frame(t,0,SLIDE),frame(t,1,SLIDE))
                # Two variants per stage, even after repeated switches.
                self.assertEqual(recolor.call_count,4)
            for t in (1.,1.65,3.65,5.65,6.85,8.85,10.85,12.85,14.85,15.65,16.85):
                self.assertEqual(frame(t,0),frame(t,1),(layout,t))
            with self.assertRaises(ValueError):
                frame(1,2)
        with self.assertRaisesRegex(ValueError,"外部确认视频"):
            resolve(self.song,preview=self.song/"track.wav",pink_star_heads=True)

    def test_pink_star_keeps_rim_shadows_and_alpha(self):
        fmt=sk.ColorType.kRGBA_8888_ColorType
        rgba=np.array([[(255,255,255,255),(0,0,0,180),(0,80,250,255),
                        (0,220,245,255),(0,140,255,85),(0,0,0,0),
                        (255,230,0,255),(255,96,0,255)]],dtype=np.uint8)
        img=sk.Image.fromarray(rgba,colorType=fmt)
        pink=skin.pink_star(img).toarray(colorType=fmt)
        np.testing.assert_array_equal(pink[:,:,3],rgba[:,:,3])
        np.testing.assert_array_equal(pink[:,:2],rgba[:,:2])
        np.testing.assert_array_equal(pink[:,5:],rgba[:,5:])
        self.assertTrue((pink[0,2:5,0]>220).all())
        self.assertTrue((pink[0,2:5,2]>pink[0,2:5,1]+70).all())
        self.assertLess(pink[0,2,1],pink[0,3,1])

    def test_pink_star_samples_tap_fill_and_ignores_white_edges(self):
        fmt=sk.ColorType.kRGBA_8888_ColorType
        def image(*rgb):
            return sk.Image.fromarray(np.array([[(*c,255) for c in rgb]],dtype=np.uint8),colorType=fmt)
        star=image((0,80,249),(0,155,255),(0,247,247))
        for shades in ([(255,20,120),(255,75,168),(255,126,214)],
                       [(245,60,152),(248,80,171),(252,112,204)]):
            tap=image((255,255,255),shades[2],shades[0],(0,0,0),shades[1])
            result=skin.pink_star(star,tap).toarray(colorType=fmt)
            np.testing.assert_array_equal(result[0,:,:3],shades)
            solid=skin.pink_star(image((0,255,255)),tap).toarray(colorType=fmt)
            np.testing.assert_array_equal(solid[0,0,:3],shades[1])

    def test_star_skin_files_override_automatic_color(self):
        from zipfile import ZipFile
        (self.song/"maidata.txt").write_text("&inote_5=(120){4},,1-5[4:1],,,,2-5[4:1]*-7[4:1],E")
        archive=self.song/"custom.zip"
        with ZipFile(archive,"w") as z:
            for key in ("star","star_double","star_each","star_pink","star_pink_double"):
                z.write(self.skin_dir/"StarSkins/star.png","StarSkins/"+key+".png")
            for key in ("slide","slide_each"):
                z.write(self.skin_dir/("SlideSkins/"+key+".png"),"SlideSkins/"+key+".png")
        p=resolve(self.song,skin=archive,pink_star_heads=True)
        f=p.film(540)
        with patch.object(skin,"pink_star",side_effect=AssertionError("unexpected recolor")):
            f.frame(.85)
            f.frame(2.85)
        self.assertIs(f.stage.images["star_pink"],p.tl.skin.images["star_pink"])
        self.assertIs(f.stage.images["star_pink_double"],p.tl.skin.images["star_pink_double"])

    def test_visibility_wire_format_raw_and_leased(self):
        p=resolve(self.song)
        replies=io.BytesIO()
        n=540*960*4
        with (self.song/"ring").open("w+b") as slot:
            slot.truncate(n*6)
            data=mmap.mmap(slot.fileno(),0)
            with patch.dict(os.environ,{"MAI_PREVIEW_HEIGHT":"540"}),patch("studio.live._frame_memory",return_value=data):
                serve(p,["frame .85 540 1 0 v=31 3","frame .85 540 1 0 v=0",
                         "cutframe 2.85 540 1 0 v=0 pink=1 4","frame 2.85 540 1 0 v=0 pink=1",
                         "frame .85 540 1 0 v=128 0","quit"],replies)
            slot.seek(3*n)
            expected=p.film(540)
            expected.stage.hidden=31
            self.assertEqual(slot.read(n),expected.frame(.85).tobytes())
            expected.stage.hidden=0
            replies.seek(0)
            self.assertEqual(struct.unpack("<ii",replies.read(8)),(0,n))
            self.assertEqual(replies.read(n),expected.frame(.85).tobytes())
            expected.stage.pink_star_heads=True
            pink=expected.frame(2.85).tobytes()
            self.assertEqual(slot.read(n),pink)
            self.assertEqual(struct.unpack("<ii",replies.read(8)),(0,n))
            self.assertEqual(replies.read(n),pink)
            self.assertLess(struct.unpack("<i",replies.read(4))[0],0)

    def test_end_card_short_tail_and_seek(self):
        for layout in ("rhythm","focus"):
            p=resolve(self.song,layout=layout)
            last=p.tl.chart.last_sound
            p.tl.end=last+.2
            f=p.film(540)
            self.assertEqual(f.card.opacity(last),0)
            self.assertEqual(f.card.opacity(last+.1),1)
            before=f.frame(last-.05).copy()
            with patch.object(f.card,"scores",wraps=f.card.scores) as scores:
                f.frame(last+.12)
                self.assertEqual(scores.call_count,1)
                np.testing.assert_array_equal(f.frame(last-.05),before)
                self.assertEqual(scores.call_count,1)

    def test_pcm_wrap_is_sample_exact_after_seek(self):
        p=resolve(self.song,mode="mix")
        for speed in (.25,.73,1.,1.5,4.):
            for lo,hi in ((.1,.116),(.5,1.0),(.9,2.225)):
                start=lo+(hi-lo)*.65
                one=np.hstack(list(pcm(p,lo,hi,speed)))
                first=round((hi-start)*48000/speed)
                prefix=one[:,-first:] if one.shape[1]<live.PACKET else np.hstack(list(pcm(p,start,hi,speed)))
                expected=np.hstack([prefix,one,one])
                stream=loop_pcm(p,start,hi,speed,lo)
                parts=[]
                try:
                    while sum(b.shape[1] for b in parts)<expected.shape[1]:
                        parts.append(next(stream))
                finally:
                    stream.close()
                np.testing.assert_array_equal(np.hstack(parts)[:,:expected.shape[1]],expected)

    def test_cached_loops_and_streaming_fallback(self):
        p=resolve(self.song,mode="track")
        for cap,opens in ((live.LOOP_CACHE_SAMPLES,1),(0,3)):
            with patch.object(live,"LOOP_CACHE_SAMPLES",cap),patch.object(live,"decoder",wraps=live.decoder) as decode:
                stream=loop_pcm(p,.4,1.,1.,.4)
                try:
                    runs=[np.hstack([next(stream),next(stream)]) for _ in range(3)]
                    self.assertEqual(decode.call_count,opens)
                    for b in runs[1:]:np.testing.assert_array_equal(b,runs[0])
                finally:
                    stream.close()
        m=Monitor(p)
        self.addCleanup(m.close)
        for bad in ("loop 1 1 1 1","loop .2 .9 1 .3","loop 0 99 1 0","loop .1 .101 1 .1"):
            with self.assertRaises(ValueError):m.request(bad)
        self.assertTrue(m.request("loop .2 .7 .8 .1"))
        m.request("stop")
        self.assertEqual(m.request("next"),b"")
