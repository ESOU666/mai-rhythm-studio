"""Smoke-test the packaged engine with no library, then a disposable external library."""
import json
import os
import plistlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]


def check(app):
    resources=app.resolve()/"Contents/Resources"
    engine=resources/"Engine"
    for name in ("RESOURCES.md","LICENSE","THIRD_PARTY.md","VERSION"):
        if not (resources/name).is_file():
            raise RuntimeError("Missing "+name)
    if (engine/"studio/assets").exists():
        raise RuntimeError("Local asset folder included")
    for name in ("raster.py","native/build.py","native/raster.cpp"):
        if (engine/"studio"/name).read_bytes()!=(ROOT/"studio"/name).read_bytes():
            raise RuntimeError("Packaged compositor differs from source: "+name)
    if not (engine/"studio/native/osx-arm64/MaiRaster.dylib").is_file():
        raise RuntimeError("Missing native compositor")
    if (engine/"licenses/LXNS-LICENSE.txt").read_bytes()!=(ROOT/"studio/LXNS-LICENSE.txt").read_bytes():
        raise RuntimeError("Missing or changed slide timing license")
    if any((engine/"lib").glob("*.dist-info/RECORD")):
        raise RuntimeError("pip manifests can expose local build paths")
    if os.environ.get("MAI_RELEASE_MEDIA"):
        for file in ("FFmpeg-build.txt","FFmpeg-LICENSE.md","FFmpeg-COPYING.GPLv2",
                     "FFmpeg-COPYING.LGPLv2.1","x264-AUTHORS","x264-COPYING"):
            if not (engine/"licenses"/file).read_bytes().strip():
                raise RuntimeError("Missing release notice "+file)
        bundled=engine/"lib/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v7.1"
        if bundled.read_bytes()!=(Path(os.environ["MAI_RELEASE_MEDIA"])/"ffmpeg").read_bytes():
            raise RuntimeError("Bundled FFmpeg differs from the release build")
    subprocess.run(["codesign","--verify","--deep","--strict",app],check=True)
    env={**os.environ,"PYTHONPATH":str(engine/"lib"),"PYTHONNOUSERSITE":"1"}
    def run(*args):
        proc=subprocess.run(["/usr/bin/python3","-s","-B",engine/"make.py",*args],
                            env=env,cwd=engine,capture_output=True,text=True,timeout=60)
        if proc.returncode:
            raise RuntimeError(proc.stderr[-1200:])
        return proc.stdout
    version=(ROOT/"VERSION").read_text().strip()
    info=plistlib.loads((resources.parent/"Info.plist").read_bytes())
    if ((resources/"VERSION").read_text().strip()!=version
            or info["CFBundleShortVersionString"]!=version.split("-",1)[0]
            or run("--version").strip()!="Mai Rhythm Studio v"+version):
        raise RuntimeError("The app, CLI and source must carry the same release version")
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        text=ROOT/"examples/And-Revive/maidata.txt"
        song=root/"example.adx"
        with ZipFile(song,"x") as z:
            z.write(text,"song/maidata.txt")
        info=json.loads(run(song,"-d","5","--info"))
        if info["counts"]["total"]!=1124 or not info["missing_skin_slots"]:
            raise RuntimeError("Unexpected chart or implicit skin")
        run(song,"-d","5","--analysis",root/"analysis")
        for file in ("analysis.json","events.csv","sounds.csv"):
            if not (root/"analysis"/file).is_file():
                raise RuntimeError("No analysis file "+file)
        subprocess.run([sys.executable,ROOT/"tests/fixtures/media.py",root],check=True)
        options=(song,"-d","5","--skin",root/"Skins/skin","--sounds",root/"sounds/sfx")
        bank=root/"sounds/sfx"
        (bank/"answer_clock.wav").write_bytes((bank/"answer.wav").read_bytes())
        opening=json.loads(run(*options,"--clock-count","3","--count-in","before","--info"))
        if opening["cue_counts"].get("answer_clock")!=3 or opening["pre_roll_seconds"]<=0:
            raise RuntimeError("Count-in missing from the packaged engine")
        locked=("--keep-note-speed","--slide-delay","-0.3","--pink-star-heads")
        info=json.loads(run(*options,*locked,"--export-speed","0.75","--info"))
        if not info["keep_note_speed"] or info["slide_delay"]!=-.3 or not info["pink_star_heads"]:
            raise RuntimeError("Playback settings missing from the packaged engine")
        if info["missing_skin_slots"] or info["missing_sound_slots"]:
            raise RuntimeError("External material not recognized")
        for mode in ("rhythm","focus"):
            output=root/(mode+".mp4")
            run(*options,*(locked if mode=="focus" else ()),"--layout",mode,"--height","540","--fps","30","--export-speed",
                "0.75","--start","35","--duration","0.3","-o",output)
            import imageio_ffmpeg
            count,_=imageio_ffmpeg.count_frames_and_secs(str(output))
            if count!=12:
                raise RuntimeError("Unexpected frame count "+str(count))
    print("Packaged engine passed: ADX, analysis, external assets and two 12-frame exports.")


if __name__=="__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"Mai Rhythm Studio.app")
