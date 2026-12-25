"""Ordinary chart playback and whole-song export never require a video preset."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

from studio.effects import SR
from studio.produce import report, resolve
from studio.simai import parse
from studio.timing import Timeline


class NativeClockTests(unittest.TestCase):
    def test_opening_comes_from_notation(self):
        c=parse("&title=[DX] Latent Kingdom\n&shortid=11612\n&first=0\n&inote_5=(201){1},,{8}3,5,4,6,5h[4:1],,6,,E")
        t=Timeline(c)
        self.assertEqual((t.origin,t.segment_origin,t.film_start,t.intro),(0.,0.,0.,0.))
        self.assertEqual(t.times,c.times)
        self.assertAlmostEqual(t.times[0],8*60/201)
        self.assertEqual(t.points[0].bar,3)
        self.assertEqual(t.segment(t.times[0])[0],3)
        self.assertEqual((t.tap_speed,t.touch_speed,t.slide_offset),(7,7,0))
        self.assertFalse(t.manual_motion)
        self.assertFalse(t.config)
        self.assertFalse((Path(__file__).resolve().parents[1]/"studio"/"profiles.json").exists())

    def test_user_settings_only(self):
        c=parse("&inote_5=(200){4}1,2,(25){8},(200){4}4,5,E")
        original=Timeline(c)
        self.assertEqual([bpm for _,_,bpm in original.chart.tempos],[200,25,200])
        override=Timeline(c,{"tap_speed":8.0,"touch_speed":7.5,"slide_offset":.1,"display_bpm":200,"intro":.25})
        self.assertEqual((override.tap_speed,override.touch_speed,override.slide_offset),(8,7.5,.1))
        self.assertEqual(len(override.chart.tempos),1)
        self.assertEqual(original.chart.times,override.chart.times)
        self.assertEqual(override.film_start,-.25)
        with self.assertRaises(ValueError):
            Timeline(c,{"motion":"reference"})

    def test_playback_uses_recording_length_without_grid_padding(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"maidata.txt").write_text("&inote_5=(120){4}1,2,3,4,E")
            for duration in (2.75,6.25):
                with wave.open(str(root/"track.wav"),"wb") as w:
                    w.setparams((2,2,SR,0,"NONE","uncompressed"))
                    w.writeframes(bytes(round(duration*SR)*4))
                p=resolve(root,export_speed=.5)
                d=report(p)
                self.assertEqual(d["intro_seconds"],0)
                self.assertEqual(d["progress_seconds"],duration)
                self.assertEqual(d["film_seconds"],duration*2)
                self.assertEqual(p.tl.film_start,0)
                self.assertEqual(p.tl.film_end,duration)
