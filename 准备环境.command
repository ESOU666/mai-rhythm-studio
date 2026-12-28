#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo "请在 Apple Silicon Mac 原生终端运行。Use a native Apple Silicon terminal." >&2
    exit 1
fi
if ! xcrun --find swiftc >/dev/null 2>&1 || ! xcrun --find clang++ >/dev/null 2>&1; then
    echo "安装 Apple Command Line Tools 后重试。Run xcode-select --install first." >&2
    exit 1
fi
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
unset PYTHONPATH PYTHONHOME
echo "[1/5] Python dependencies"
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
echo "[2/5] .NET NativeAOT · MajdataFrames"
source tools/dotnet-sdk.sh
.venv/bin/python majdata/build.py
echo "[3/5] C++ · MaiTempo / MaiRaster"
.venv/bin/python studio/native/build.py
echo "[4/5] Python tests"
.venv/bin/python -m unittest discover -s tests -q
echo "[5/5] Swift · Mai Rhythm Studio"
bash mac/build.sh
echo "构建完成 / Built ${STUDIO_APP:-Mai Rhythm Studio.app}"
echo "首次使用请阅读 RESOURCES.md 并在应用中设置资源目录。"
