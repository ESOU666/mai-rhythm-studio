"""Build the local audio and RGBA adapters. No network or package manager."""
from pathlib import Path
import os
import subprocess
import sys

SRC=Path(__file__).resolve().parent
sys.path.insert(0,str(SRC.parents[1]))
from studio.majdata import binary


def build(name,source):
    target=binary().with_name(name+binary().suffix)
    target.parent.mkdir(parents=True,exist_ok=True)
    tmp=target.with_suffix(".new"+target.suffix)
    flags=(["-dynamiclib","-mmacosx-version-min=13.0","-Wl,-install_name,@rpath/"+target.name]
           if sys.platform=="darwin" else ["-shared","-fPIC"])
    subprocess.run([os.environ.get("CXX","c++"),"-std=c++17","-O3","-DNDEBUG",*flags,
                    str(SRC/source),"-o",str(tmp)],check=True)
    if sys.platform=="darwin":
        subprocess.run(["codesign","--force","--sign","-",str(tmp)],check=True)
        subprocess.run(["codesign","--verify",str(tmp)],check=True)
    os.replace(tmp,target)
    print(target)


if __name__=="__main__":
    build("MaiTempo","tempo/tempo.cpp")
    build("MaiRaster","raster.cpp")
