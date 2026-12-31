"""Generate disposable geometry and PCM test signals. Never shipped in the app."""
import argparse
from pathlib import Path
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))

from studio.effects import GAINS, SR
from studio.wardrobe import SLOTS


def generate(root, *, fallback=False):
    """Write only to fresh test directories and return the two resource paths."""
    root=Path(root)
    skin=root/("Skins/default" if fallback else "Skins/skin")
    sounds=root/("SFX" if fallback else "sounds/sfx")
    skin.mkdir(parents=True)
    sounds.mkdir(parents=True)
    folders={name.lower():name for name in ("TapSkins","HoldSkins","StarSkins",
             "SlideSkins","WifiSkins","TouchSkins","TouchHoldSkins","NoteGuideSkins")}
    for index,(name,key) in enumerate(SLOTS.items()):
        if key.startswith("star_pink"):
            continue  # Exercise the same fallback as a standard MajdataPlay skin.
        path=Path(name)
        dest=skin/folders.get(path.parent.name,"")/path.name
        dest.parent.mkdir(parents=True,exist_ok=True)
        # A square registration mark for centroid measurements and sparse
        # stripes for testing rotated alpha bounds. No game art is required.
        if key.startswith(("arc","each_line_")):
            im=Image.new("RGBA",(512,512))
            pen=ImageDraw.Draw(im)
            pen.line((80,42,270,84),fill=(128,239,53,180),width=4)
            pen.line((350,194,478,143),fill=(230,52,176,110),width=5)
        else:
            im=Image.new("RGBA",(122,122))
            pen=ImageDraw.Draw(im)
            color=(0,110,255,255) if key in ("star","star_double") else (255,255,255-index,255)
            # Keep the pale pink registration mark visible to the luma test.
            if key=="tap":color=(255,126,214,255)
            pen.rectangle((22,22,99,99),outline=color,width=13)
        im.save(dest)
    t=np.arange(SR//10)/SR
    for index,key in enumerate(sorted(GAINS)):
        tone=15000*np.cos(t*2*np.pi*(310+index*30))*np.exp(-18*t)
        stereo=np.column_stack([tone,np.roll(tone,6)]).astype("<i2")
        name="touch_Hold_riser" if key=="touch_hold_riser" else key
        with wave.open(str(sounds/(name+".wav")),"wb") as out:
            out.setparams((2,2,SR,0,"NONE","not compressed"))
            out.writeframes(stereo.tobytes())
    return skin,sounds


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("temporary_directory",type=Path)
    generate(parser.parse_args().temporary_directory)
