"""Build a self-contained MajdataPlay frame library for the current machine."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys

from bind import ROOT, generate

sys.path.insert(0,str(ROOT.parent))
from studio.majdata import binary


def main():
    cli=argparse.ArgumentParser(description="编译 MajdataPlay 离屏帧库，需要 .NET 10 SDK 和系统编译工具")
    cli.add_argument("--no-restore", action="store_true", help="已还原依赖时仅执行本机编译")
    args=cli.parse_args()
    if not shutil.which("dotnet"):
        raise SystemExit("请安装 .NET 10 SDK 后再从源代码编译。本机库已包含在 Mac 应用里。")
    generate()
    dest=binary()
    rid=dest.parent.name
    env={**os.environ, "DOTNET_NOLOGO":"1", "DOTNET_CLI_TELEMETRY_OPTOUT":"1"}
    if not args.no_restore:
        subprocess.run(["dotnet","restore","--locked-mode","-r",rid,"--disable-build-servers"],check=True,cwd=ROOT,env=env)
    subprocess.run(["dotnet","publish","--no-restore","--disable-build-servers",
                    "-p:UseSharedCompilation=false","-c","Release","-r",rid],
                   cwd=ROOT,env=env,check=True)
    src=ROOT/"bin"/"Release"/"net10.0"/rid/"publish"/dest.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp=dest.with_suffix(".new")
    shutil.copy2(src,tmp)
    if sys.platform=="darwin":
        subprocess.run(["codesign","--verify",str(tmp)],check=True)
    os.replace(tmp,dest)
    print(dest)


if __name__=="__main__":
    main()
