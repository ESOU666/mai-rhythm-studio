"""Read a local MajdataPlay note skin, in place. No code or paths from a ZIP
are extracted. Only the recognized case-insensitive PNG basenames are decoded.
"""
import hashlib
from io import BytesIO
from functools import lru_cache
from .effects import archived_sfx, library
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, BadZipFile

from PIL import Image
import skia as sk


def slots():
    out={}
    def add(folder,names):
        for item in names:
            source, _, target=item.partition("=")
            out[f"{folder}/{source}.png".lower()] = target or source
    add("TapSkins",["tap","tap_each","tap_break","tap_ex"])
    add("HoldSkins",["hold","hold_each","hold_break","hold_ex","hold_on",
                     "hold_each_on","hold_break_on"])
    add("StarSkins",["star"+s+d for s in ("","_each","_break","_ex","_pink") for d in ("","_double")])
    add("SlideSkins",["slide","slide_each","slide_break"])
    add("WifiSkins",[f"wifi{s}_{i}" for s in ("","_each","_break") for i in range(11)])
    add("TouchSkins",["touch","touch_each","touch_break","touch_point","touch_point_each",
                      "touch_break_point=touch_point_break","touch_just"]+
                     [f"touch_border_{n}{s}" for n in (2,3) for s in ("","_each")]+
                     [f"touch_break_border_{n}=touch_border_{n}_break" for n in (2,3)])
    add("TouchHoldSkins",[f"touchhold{s}_{i}" for s in ("","_break") for i in range(4)]+
                         ["touchhold_border","touchhold_break_border"])
    add("NoteGuideSkins",["Normal=arc","Slide=arc_star","Break=arc_break","Each=arc_each",
                          "Hold_End=hold_end","Hold_Each_End=hold_end_each","Hold_Break_End=hold_end_break"]+
                         [f"EachLine{n}=each_line_{n}" for n in range(1,5)])
    out["outline.png"]="outline"
    return out


DEFAULT=Path(__file__).with_name("assets")/"Skins/default"
SLOTS=slots()
FLAT={k.split("/")[-1]:v for k,v in SLOTS.items() if not v.startswith("arc")}
MAX_FILE=12*1024*1024
MAX_TEXTURES=52_000_000


def select(records):
    groups={}
    for name,data in records:
        path=PurePosixPath(name.replace("\\","/").lower())
        if path.is_absolute() or ".." in path.parts or "__macosx" in path.parts:
            continue
        key="/".join(path.parts[-2:])
        if key in SLOTS and "/" in key:
            prefix,slot=path.parent.parent,SLOTS[key]
        elif path.name in FLAT and (len(path.parts)==1 or path.name=="outline.png"):
            prefix,slot=path.parent,FLAT[path.name]
        else:
            continue
        group=groups.setdefault(prefix,{})
        if slot in group:
            raise ValueError(f"皮肤文件重名 {name}")
        group[slot]=data
    candidates={k:v for k,v in groups.items() if set(v)-{"outline"}}
    if not candidates:
        raise ValueError("皮肤里没有找到 TapSkins/tap.png、SlideSkins/slide.png 等可用图案")
    if len(candidates)>1:
        defaults=[k for k in candidates if k.name=="default"]
        if len(defaults)!=1:
            raise ValueError("检测到多套皮肤，请选择其中一套所在的目录或 ZIP")
        return defaults[0],candidates[defaults[0]]
    return next(iter(candidates.items()))


class Skin:
    def __init__(self,path):
        path=Path(path).expanduser().resolve()
        self.name=path.stem if path.is_file() else path.name
        self.path=path
        self.sounds={}
        self.images={}
        self.hashes={}
        self.area=0
        if path.is_dir():
            for sub in ("Assets/StreamingAssets", "StreamingAssets", "."):
                base=path/sub
                if (base/"Skins/default").is_dir():
                    path=base/"Skins/default"
                    self.name="default"
                    if (base/"SFX").is_dir():
                        self.sounds=library(base/"SFX")
                    break
            # Limit discovery to a pack or one parent directory. Do not scan
            # a home folder recursively when an incorrect path is supplied.
            entries=[]
            for pattern in ("*","*/*","*/*/*"):
                for file in path.glob(pattern):
                    if file.suffix.lower()!=".png" or not file.is_file():
                        continue
                    if path not in file.resolve().parents:
                        continue
                    entries.append((file.relative_to(path).as_posix(),file))
            prefix,table=select(entries)
            if prefix.name=="default":self.name="default"
            for key,file in table.items():
                if file.stat().st_size>MAX_FILE:
                    raise ValueError(f"皮肤图案过大 {file.name}")
                self.load(key,file.read_bytes())
        elif path.is_file() and path.suffix.lower()==".zip":
            try:
                with ZipFile(path) as z:
                    prefix,table=select((i.filename,i) for i in z.infolist() if not i.is_dir())
                    if prefix.name=="default":self.name="default"
                    self.sounds=archived_sfx(z)
                    for key,entry in table.items():
                        if entry.file_size>MAX_FILE or entry.flag_bits&1:
                            raise ValueError(f"皮肤图案过大或 ZIP 已加密 {key}")
                        self.load(key,z.read(entry))
            except BadZipFile as exc:
                raise ValueError("皮肤 ZIP 校验失败") from exc
        else:
            raise ValueError("请选择一套 MajdataPlay 皮肤的目录或 ZIP 文件")

    def load(self,key,data):
        try:
            with Image.open(BytesIO(data)) as pic:
                if pic.format!="PNG" or min(pic.size)<1 or max(pic.size)>4096:
                    raise ValueError(f"皮肤图案需要不超过 4096 像素的 PNG 文件 {key}")
                self.area+=pic.width*pic.height
                if self.area>MAX_TEXTURES:
                    raise ValueError("皮肤图片的总像素数过大")
                pic.verify()
            image=sk.Image.MakeFromEncoded(sk.Data.MakeWithCopy(data))
            if image is None:
                raise ValueError(f"无法识别皮肤图案 {key}")
            image=image.makeRasterImage()
            if image is None:
                raise ValueError(f"皮肤图案解码失败 {key}")
        except (OSError,RuntimeError,SyntaxError) as exc:
            raise ValueError(f"无法读取皮肤图案 {key}") from exc
        self.images[key]=image.withDefaultMipmaps()
        self.hashes[key]=hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=1)
def default_skin():
    # The public source distribution has no bundled game artwork.
    return Skin(DEFAULT) if DEFAULT.is_dir() else None


def discover_skin(source, chosen, discover):
    if chosen:
        return Skin(chosen)
    if discover and source.name.lower()=="maidata.txt":
        for root in (source.parent,source.parent.parent):
            for name in ("skin","skin.zip","Skins/default","StreamingAssets","Assets/StreamingAssets"):
                p=root/name
                if p.is_file() or (p.is_dir() and ((p/"Skins/default").is_dir() or any(p.glob("*/*.png")))):
                    return Skin(p)
            # Look only for explicit resource names, never arbitrary song ZIPs.
            zips=[p for p in root.glob("*.zip") if any(v in p.stem.lower()
                  for v in ("streamingassets","majdataplay","skins","default"))]
            if len(zips)==1:
                return Skin(zips[0])
    return default_skin()


def missing(tl):
    """Required note types are strict. Do not replace absent glyphs with other artwork."""
    from collections import Counter
    c=tl.chart
    counts=Counter(s.head for s in c.slides)
    shared=Counter((s.head,s.legs[0].start) for s in c.slides)
    required=set()
    for e in c.events:
        for h in e.hits:
            tag="_break" if h.brk else "_each" if len(e.hits)>1 else ""
            if h.touch:
                required.add("touch_point"+tag)
                if h.held and h.length:
                    prefix="touchhold_break" if h.brk else "touchhold"
                    required.add(prefix+"_border")
                    required.update(prefix+"_"+str(i) for i in range(4))
                else:
                    required.add("touch"+tag)
            else:
                kind="hold" if h.length else "star" if h.star else "tap"
                tail="_double" if h.star and shared[e.time,int(h.pad)]>1 else ""
                required.add(kind+tag+tail)
                if h.ex:required.add(kind+"_ex"+tail)
    for s in c.slides:
        tag="_break" if s.brk else "_each" if counts[s.head]>1 else ""
        required.add("star"+tag)
        if s.legs[0].shape=="w":
            required.update("wifi"+tag+"_"+str(i) for i in range(11))
        else:
            required.add("slide"+tag)
    skin=tl.skin or default_skin()
    return sorted(required.difference(skin.images if skin else ()))
