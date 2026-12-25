"""Index local charts for the Mac menu without extracting audio or loading the renderer."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZipFile, BadZipFile
import zlib

from .simai import decode_text, fields, levels

MAX_CHART = 8 * 1024**2
RESERVED = {"songs", "skins", "sounds", "archives", "references", "exports"}


def chart_bytes(source):
    if source.name.lower() == "maidata.txt":
        if source.stat().st_size > MAX_CHART:
            raise ValueError("谱面过大")
        return source.read_bytes()
    with ZipFile(source) as z:
        charts = [i for i in z.infolist() if not i.is_dir() and "__MACOSX" not in i.filename
                  and PurePosixPath(i.filename.replace("\\", "/")).name.lower() == "maidata.txt"]
        if len(charts) != 1 or charts[0].file_size > MAX_CHART or charts[0].flag_bits & 1:
            raise ValueError("请使用未加密的单曲包")
        return z.read(charts[0])


def scan(root):
    root = Path(root)
    folders, archives, skipped = [], [], []
    for folder in (root / "Songs", root):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".") or (folder == root and path.name.lower() in RESERVED):
                continue
            if path.is_dir():
                file = path / "maidata.txt"
                if file.is_file():
                    folders.append(file)
            elif path.suffix.lower() in (".zip", ".adx") and path.is_file():
                archives.append(path)
    rows = []
    seen = set()
    for path in folders + archives:
        try:
            raw = chart_bytes(path)
            digest = sha256(raw).digest()
            if digest in seen:
                continue
            data = fields(decode_text(raw))
            if not levels(data):
                raise ValueError("没有可用的谱面")
            fallback = path.parent.name if path.name == "maidata.txt" else path.stem
            title = re.sub(r"^\[(?:SD|DX)\]\s*", "", data.get("title",""), flags=re.I)
            title = " ".join(title.split()) or fallback
            key = data.get("shortid", "")
            rows.append(dict(path=str(path), title=title, code=key.zfill(6) if key.isdigit() else ""))
            seen.add(digest)
        except (OSError, ValueError, RuntimeError, BadZipFile, EOFError, zlib.error):
            skipped.append(str(path.relative_to(root)))
    titles = Counter(row["title"] for row in rows)
    for row in rows:
        if titles[row["title"]] > 1:
            p = Path(row["path"])
            row["title"] += " · " + (p.parent.name if p.name == "maidata.txt" else p.name)
    rows.sort(key=lambda row: row["title"].casefold())
    return dict(songs=rows, skipped=skipped)


if __name__ == "__main__":
    print(json.dumps(scan(sys.argv[1])))
