"""Read a single-song ZIP or ZIP-based AstroDX .adx in private temporary storage."""
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from contextlib import contextmanager
from zipfile import ZipFile, BadZipFile
import shutil
from .effects import SUPPORTED

MEDIA = {"maidata.txt","track.mp3","track.ogg","track.wav","track.flac","track.m4a",
         "bg.png","bg.jpg","cover.png","cover.jpg","chart.mp4","chart.mov","marks.json"}
MEDIA.update(f"marks_{n}.json" for n in range(1,8))


@contextmanager
def unpack(source):
    source=Path(source)
    if source.suffix.lower() not in (".zip",".adx") or source.is_dir():
        yield source
        return
    with TemporaryDirectory(prefix="mai-song-") as tmp:
        folder=Path(tmp)
        try:
            with ZipFile(source) as z:
                names=[(info,PurePosixPath(info.filename.replace("\\","/"))) for info in z.infolist()
                       if not info.is_dir() and "__MACOSX" not in info.filename]
                roots=[p.parent for info,p in names if p.name.lower()=="maidata.txt"]
                if len(roots)!=1:
                    raise ValueError("请使用只含一个 maidata.txt 的单曲 ADX 或 ZIP")
                for info,p in names:
                    base=p.name.lower()
                    is_effect=p.parent==roots[0]/"sounds" and base in SUPPORTED
                    if not is_effect and (p.parent!=roots[0] or base not in MEDIA):
                        continue
                    limit=(8*1024**2 if is_effect else 2*1024**3 if base.endswith((".mp4",".mov")) else
                           8*1024**2 if base.endswith((".txt",".json")) else 256*1024**2)
                    if info.file_size>limit:
                        raise ValueError(f"{base} 文件过大，请直接导入目录")
                    # Only fixed, recognized basenames can ever be written.
                    dst_dir=folder/"sounds" if is_effect else folder
                    dst_dir.mkdir(exist_ok=True)
                    with z.open(info) as src,(dst_dir/base).open("xb") as dst:
                        shutil.copyfileobj(src,dst,length=256*1024)
        except BadZipFile as exc:
            raise ValueError("无法读取单曲包，请选择 ZIP 格式的 AstroDX .adx 或 .zip 文件") from exc
        yield folder/"maidata.txt"
