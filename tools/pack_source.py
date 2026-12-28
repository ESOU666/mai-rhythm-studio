"""Audit one committed source tree and export precisely that tree, never the working directory."""
import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile
from io import BytesIO

ROOT=Path(__file__).resolve().parents[1]
PUBLIC={"LICENSE","README.md","CHANGELOG.md",
        "THIRD_PARTY.md","RESOURCES.md","VERSION","global.json",
        "requirements.txt","准备环境.command","make.py",".gitattributes",".gitignore"}
DIRS={".github","docs","examples","mac","majdata","studio","tests","tools"}
ALLOWED={".md",".sh",".py",".swift",".c",".cpp",".h",".cs",".csproj",".plist",
         ".txt",".json",".yml",".yaml"}
SPECIAL={"docs/welcome.png","docs/tsunagite.png","mac/Studio.icns","studio/fonts/SourceCodePro-Regular.ttf","majdata/upstream/LICENSE"}
NEEDED={"LICENSE","README.md","VERSION","majdata/upstream/LICENSE","majdata/upstream/SOURCE.json",
        "studio/native/build.py","studio/native/raster.cpp","studio/raster.py",
        "studio/fonts/OFL.md","studio/LXNS-LICENSE.txt","studio/native/tempo/LICENSE.txt",
        "studio/native/tempo/signalsmith-linear/LICENSE.txt","examples/And-Revive/LICENSE.md",
        "examples/And-Revive/maidata.txt","THIRD_PARTY.md","RESOURCES.md"}
PRIVATE=re.compile(rb'(/' rb'Users/[^/\s]+/|/' rb'Volumes/[^/\s]+/|-----BEGIN [A-Z ]*PRIVATE KEY-----'
                   rb'|github_pat_[a-zA-Z0-9_]{40,}|gh[pousr]_[A-Za-z0-9]{36,})')


def allowed(name):
    p=PurePosixPath(name)
    if name in PUBLIC or name in SPECIAL:
        return True
    if p.is_absolute() or not p.parts or p.parts[0] not in DIRS:
        return False
    if {"..","__pycache__","bin","obj","Generated","assets","node_modules"} & set(p.parts):
        return False
    if p.parts[0]=="examples":
        return name in {"examples/And-Revive/maidata.txt","examples/And-Revive/LICENSE.md"}
    return p.name.lower()!="maidata.txt" and p.suffix.lower() in ALLOWED


def audit(data):
    with zipfile.ZipFile(BytesIO(data)) as z:
        names=set()
        for member in z.infolist():
            if member.is_dir():
                continue
            name=member.filename
            # git archive uses a single top-level folder.
            name=name.split("/",1)[-1]
            if not allowed(name) or name in names or member.external_attr>>28==10:
                raise ValueError("Unexpected source entry: "+name)
            names.add(name)
            content=z.read(member)
            if PRIVATE.search(content):
                raise ValueError("Check private data in "+name)
        if NEEDED-names:
            raise ValueError("Missing notices or sources: "+str(sorted(NEEDED-names)))
        return len(names)


def package(root=ROOT):
    def git(*args):
        return subprocess.check_output(["git","-C",str(root),*args])
    if Path(git("rev-parse","--show-toplevel").decode().strip()).resolve()!=root.resolve():
        raise ValueError("Use the standalone Mai Rhythm Studio repository")
    commit=git("rev-parse","HEAD").decode().strip()
    version=git("show",commit+":VERSION").decode().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?",version):
        raise ValueError("Invalid release version")
    prefix="mai-rhythm-studio-"+version+"/"
    packed=git("archive","--format=zip","--prefix="+prefix,commit)
    return commit,packed,audit(packed)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",nargs="?",type=Path,help="new .zip path, omit to audit only")
    args=cli.parse_args()
    commit,data,count=package()
    if args.output:
        if args.output.suffix.lower()!=".zip":
            cli.error("Use a .zip file")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open("xb") as f:
            f.write(data)
    print(commit,count,"files",len(data),"bytes",args.output or "audit only")
