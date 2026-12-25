import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from studio.catalog import scan


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.songs=self.root/"Songs"
        self.songs.mkdir()
        self.text="&title=What's up? Pop!\n&lv_5=13+\n&lv_6=14+\n&inote_5=(120)1,E\n&inote_6=(120)2,E"

    def test_rescan_add_move_delete_and_unknown_id(self):
        self.assertEqual(scan(self.root)["songs"],[])
        folder=self.songs/"What's up Pop!"
        folder.mkdir()
        chart=folder/"maidata.txt"
        chart.write_text(self.text)
        self.assertEqual(scan(self.root)["songs"],[dict(path=str(chart),code="",title="What's up? Pop!")])
        folder.rename(self.root/"legacy")
        self.assertEqual(scan(self.root)["songs"][0]["path"],str(self.root/"legacy/maidata.txt"))
        (self.root/"legacy/maidata.txt").unlink()
        self.assertEqual(scan(self.root)["songs"],[])

    def test_single_archives_duplicates_and_invalid_files(self):
        for name in ("single.adx","single.zip"):
            with ZipFile(self.songs/name,"w") as z:
                z.writestr("pack/maidata.txt",self.text)
                z.writestr("__MACOSX/maidata.txt","bad")
        (self.songs/"broken.zip").write_bytes(b"invalid")
        with ZipFile(self.songs/"multi.adx","w") as z:
            for name in "ab":z.writestr(name+"/maidata.txt",self.text)
        found=scan(self.root)
        self.assertEqual(len(found["songs"]),1)
        self.assertEqual(len(found["skipped"]),2)
        folder=self.songs/"unpacked"
        folder.mkdir()
        (folder/"maidata.txt").write_text(self.text)
        self.assertEqual([s["path"] for s in scan(self.root)["songs"]],[str(folder/"maidata.txt")])

    def test_titles_encoding_and_reserved_folders(self):
        for name in ("Archives","Skins","sounds","references","Exports","legacy"):
            f=self.root/name
            f.mkdir()
            (f/"maidata.txt").write_bytes(("&shortid=834\n&title=[SD] 曲名\n&inote_5=(120)1,E").encode("cp932"))
        self.assertEqual(scan(self.root)["songs"],[dict(path=str(self.root/"legacy/maidata.txt"),title="曲名",code="000834")])


if __name__=="__main__":
    unittest.main()
