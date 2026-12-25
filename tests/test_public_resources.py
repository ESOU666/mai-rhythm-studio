"""Public checkout behavior, including external-only media and bare analysis."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fixtures import defaults, generate
from make import parser, run
from studio.effects import GAINS, audio_blocks
from studio.produce import encode, export_analysis, report, resolve, still


class PublicResourceTests(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(defaults(self.root/"absent-skin",self.root/"absent-sounds"))
        self.chart=self.root/"maidata.txt"
        self.chart.write_text("&inote_5=(120){4}1,2b,E\n&inote_6=(120){4}1,2,3,E")

    def info(self,*args):
        stream=StringIO()
        # Simulate the editor reading both subprocess streams in one pipe.
        with redirect_stdout(stream),redirect_stderr(stream):
            run(parser().parse_args([*(str(s) for s in args),"--info"]))
        return json.loads(stream.getvalue())

    def test_bare_analysis_keeps_scheduled_hits(self):
        summary=self.info(self.chart)
        self.assertEqual(summary["skin"],"")
        self.assertEqual(summary["skin_overrides"],{})
        self.assertEqual(summary["missing_skin_slots"],["tap","tap_break"])
        self.assertEqual(summary["missing_sound_slots"],["answer","break","break_tap","tap_perfect"])
        self.assertEqual(summary["sound_sha256"],{})
        self.assertEqual(summary["cue_counts"]["answer"],2)
        self.assertEqual([d["slot"] for d in self.info(self.chart,"-d","all")],[5,6])
        folder=self.root/"analysis"
        project=resolve(self.chart)
        export_analysis(project,folder)
        self.assertEqual(summary,json.loads((folder/"analysis.json").read_text()))
        with (folder/"sounds.csv").open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),5)
        self.assertTrue(all(row["file"]=="" for row in rows))
        with self.assertRaisesRegex(ValueError,"--skin"):
            still(project,0,self.root/"frame.png",540)

    def test_compat_warnings_are_json_fields(self):
        self.chart.write_text("&inote_5=(120){4}3/b,1,E")
        info=self.info(self.chart,"--compat")
        self.assertTrue(info["warnings"])
        self.assertEqual(info["counts"]["total"],2)

    def test_explicit_media_never_requires_a_bundled_bank(self):
        skin,sfx=generate(self.root)
        project=resolve(self.chart,skin=skin,sounds=sfx)
        with patch("studio.produce.bundled",side_effect=AssertionError("unused bank")):
            summary=report(project)
            self.assertEqual(summary["missing_sound_slots"],[])
            self.assertEqual(summary["missing_skin_slots"],[])
            self.assertEqual(set(summary["sound_sha256"]),set(GAINS))
            export_analysis(project,self.root/"reports")
            movie=encode(project,self.root/"render.mp4",30,540,duration=.1)
            self.assertEqual(movie["frames"],3)

    def test_only_audible_missing_cues_block_playback(self):
        skin,sfx=generate(self.root)
        (sfx/"break.wav").unlink()
        p=resolve(self.chart,skin=skin,sounds=sfx)
        self.assertEqual(report(p)["missing_sound_slots"],["break"])
        still(p,.1,self.root/"still.png",540)
        with self.assertRaisesRegex(ValueError,"break.*--sounds"):
            next(audio_blocks(p.tl,0,1,p.samples))
        quiet=resolve(self.chart,skin=skin,sounds=sfx,hit_volume=0)
        self.assertEqual(report(quiet)["missing_sound_slots"],[])
        self.assertFalse(next(audio_blocks(quiet.tl,0,1,quiet.samples,volume=0)).any())
        track=resolve(self.chart,mode="track",audio=sfx/"tap_perfect.wav")
        self.assertEqual(report(track)["missing_sound_slots"],[])

    def test_library_applies_before_archive_unpacking(self):
        skin,sfx=generate(self.root)
        library=self.root/"Songs"
        library.mkdir()
        song=library/"exercise.adx"
        with ZipFile(song,"w") as z:
            z.write(self.chart,"nested/maidata.txt")
        info=self.info(song,"-d","5")
        self.assertEqual(info["skin"],skin.name)
        self.assertEqual(info["samples"]["tap_perfect"],"tap_perfect.wav")
        self.assertEqual(info["missing_sound_slots"],[])
        skin.rename(skin.with_name("default"))
        self.assertEqual(self.info(song)["skin"],"default")
        disabled=self.info(song,"--no-discover")
        self.assertTrue(disabled["missing_skin_slots"])
        self.assertTrue(disabled["missing_sound_slots"])
