"""The public source archive is independent of the editor's local library."""
from io import BytesIO
import os
import plistlib
import re
from studio import __version__
from unittest import TestCase
from zipfile import ZipFile
from tools import pack_source


class DistributionTests(TestCase):
    def test_release_version(self):
        root=pack_source.ROOT
        version=(root/"VERSION").read_text().strip()
        self.assertEqual(__version__,version)
        info=plistlib.loads((root/"mac/Info.plist").read_bytes())
        self.assertEqual(info["CFBundleShortVersionString"],version.split("-",1)[0])
        for doc in ("README.md","CHANGELOG.md",".github/ISSUE_TEMPLATE/bug.yml"):
            self.assertRegex((root/doc).read_text(),r"\bv"+re.escape(version)+r"(?![.\w-])",doc)
        if os.environ.get("GITHUB_REF_TYPE")=="tag":
            self.assertEqual(os.environ["GITHUB_REF_NAME"],"v"+version)

    def test_exclude_local_assets_and_outputs(self):
        for name in ("studio/assets/SFX/answer.wav","studio/assets/sha256.json",
                     "studio/native/osx-arm64/MaiTempo.dylib","studio/native/osx-arm64/MaiRaster.dylib","examples/old.png",
                     "tests/song.adx","exports/movie.mp4","tools/maidata.txt",
                     "examples/another/maidata.txt",".local-only/README.md"):
            self.assertFalse(pack_source.allowed(name),name)
        for name in ("examples/And-Revive/maidata.txt","tests/fixtures/media.py","mac/Main.swift",
                     "docs/welcome.png","docs/tsunagite.png"):
            self.assertTrue(pack_source.allowed(name),name)
        self.assertFalse(pack_source.allowed("docs/other.png"))

    def test_archive_checks_contents_not_only_names(self):
        for content in (b"public",b"/"+"Users/example/private".encode()):
            data=BytesIO()
            with ZipFile(data,"w") as z:
                for name in pack_source.NEEDED:
                    z.writestr("project/"+name,content)
            if content==b"public":
                self.assertEqual(pack_source.audit(data.getvalue()),len(pack_source.NEEDED))
            else:
                with self.assertRaises(ValueError):
                    pack_source.audit(data.getvalue())
