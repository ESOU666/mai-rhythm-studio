#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
target="${STUDIO_APP:-Mai Rhythm Studio.app}"
for file in studio/native/osx-arm64/{MaiTempo,MaiRaster,MajdataFrames}.dylib .venv/bin/python; do
    if [[ ! -f "$file" ]]; then
        echo "缺少 $file。请先运行 bash 准备环境.command" >&2
        exit 1
    fi
done
# Always stage a fresh app. Incremental copies keep obsolete embedded media.
if [[ "$target" != *.app || -L "$target" ]]; then
    echo "请指定 .app 目录，不能使用符号链接。" >&2
    exit 1
fi
if [[ -e "$target" ]] && [[ "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$target/Contents/Info.plist" 2>/dev/null || true)" != local.mairhythm.studio ]]; then
    echo "目标不是 Mai Rhythm Studio，已保留原文件。" >&2
    exit 1
fi
mkdir -p "$(dirname "$target")"
work=$(mktemp -d "$(dirname "$target")/.mai-build.XXXXXXXX")
staged="$work/Mai Rhythm Studio.app"
trap 'if [[ ! -e "$work/previous.app" ]]; then rm -rf -- "$work"; fi' EXIT
bundle="$staged/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources"
cp mac/Info.plist "$bundle/Info.plist"
if test -f mac/Studio.icns; then cp mac/Studio.icns "$bundle/Resources/Studio.icns"; fi
engine="$bundle/Resources/Engine"
mkdir -p "$engine/lib"
cp make.py "$engine/"
# Explicit allowlist. Never copy a local skin, sample bank or personal media.
mkdir -p "$engine/studio/native/osx-arm64" "$engine/studio/fonts"
cp studio/*.py "$engine/studio/"
cp studio/fonts/{OFL.md,SourceCodePro-Regular.ttf} "$engine/studio/fonts/"
cp studio/native/osx-arm64/{MaiTempo,MaiRaster,MajdataFrames}.dylib "$engine/studio/native/osx-arm64/"
cp studio/native/{build.py,raster.cpp} "$engine/studio/native/"
cp studio/native/{DOTNET-LICENSE,DOTNET-NOTICES,MAJDATAPLAY-LICENSE}.txt "$engine/studio/native/"
cp -R studio/native/tempo "$engine/studio/native/"
cp RESOURCES.md "$bundle/Resources/"
cp LICENSE THIRD_PARTY.md VERSION "$bundle/Resources/"
mkdir -p "$engine/licenses"
cp studio/LXNS-LICENSE.txt "$engine/licenses/"
cp majdata/upstream/LICENSE "$engine/licenses/MajdataPlay-GPL-3.0.txt"
cp majdata/upstream/SOURCE.json "$engine/licenses/MajdataPlay-sources.json"
if [ -f majdata/README.md ]; then cp majdata/README.md "$engine/licenses/MajdataPlay-integration.md"; fi
mkdir -p "$engine/majdata"
cp -R majdata/upstream majdata/*.cs majdata/*.csproj majdata/*.py majdata/README.md majdata/packages.lock.json "$engine/majdata/"
packages=$(.venv/bin/python -c "import sysconfig; print(sysconfig.get_path('purelib'))")
for package in PIL pillow.libs imageio_ffmpeg numpy numpy.libs; do
    if [ -e "$packages/$package" ]; then cp -R "$packages/$package" "$engine/lib/"; fi
done
for entry in "$packages"/skia*.so "$packages"/{pillow,numpy,skia_python,imageio_ffmpeg}-*.dist-info; do
    if [ -e "$entry" ]; then cp -R "$entry" "$engine/lib/"; fi
done
# pip installation manifests can contain absolute paths to the build machine.
find "$engine/lib" -path '*.dist-info/RECORD' -type f -delete
if [[ -n "${MAI_RELEASE_MEDIA:-}" ]]; then
    media="$MAI_RELEASE_MEDIA"
    ffmpeg="$engine/lib/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v7.1"
    [[ -f "$ffmpeg" && -x "$media/ffmpeg" ]]
    cp "$media/ffmpeg" "$ffmpeg"
    codesign --verify --strict "$ffmpeg"
    "$ffmpeg" -version > "$engine/licenses/FFmpeg-build.txt"
    grep -q '^ffmpeg version 7\.1\.6 ' "$engine/licenses/FFmpeg-build.txt"
    grep -q -- '--enable-libx264' "$engine/licenses/FFmpeg-build.txt"
    for file in LICENSE.md COPYING.GPLv2 COPYING.LGPLv2.1; do
        tar -xOf "$media/codec-source/ffmpeg-7.1.6.tar.xz" "ffmpeg-7.1.6/$file" > "$engine/licenses/FFmpeg-$file"
    done
    for file in AUTHORS COPYING; do
        tar -xOf "$media/codec-source/x264-c24e06c.tar.gz" "*/$file" > "$engine/licenses/x264-$file"
    done
    /usr/libexec/PlistBuddy -c 'Set :LSMinimumSystemVersion 14.0' "$bundle/Info.plist"
fi
swiftc -import-objc-header mac/Shared.h -parse-as-library -module-cache-path "${CLANG_MODULE_CACHE_PATH:-${TMPDIR:-/tmp}/mai-swift-modules}" -target "$(uname -m)-apple-macosx13.0" -sdk "$(xcrun --show-sdk-path)" mac/Main.swift mac/Studio.swift mac/Practice.swift mac/Library.swift mac/Live.swift mac/PreviewView.swift -O -o "$bundle/MacOS/MaiRhythm"
find "$engine" -type d -name __pycache__ -prune -exec rm -rf {} +
if find "$engine" -type f \( -iname '*.mp4' -o -iname '*.mov' -o -iname '*.adx' -o -iname '*.wav' -o -iname '*.ogg' -o -iname '*.mp3' -o -iname '*.png' -o -iname '*.hits.flac' -o -iname 'maidata.txt' \) -print -quit | grep -q .; then
    echo "应用内发现曲包或演示媒体，已停止打包。" >&2
    exit 1
fi
codesign --force --sign - "$staged"
codesign --verify --deep --strict "$staged"
if [[ -e "$target" ]]; then mv "$target" "$work/previous.app"; fi
if ! mv "$staged" "$target"; then
    if [[ -d "$work/previous.app" ]]; then mv "$work/previous.app" "$target"; fi
    exit 1
fi
if [[ -d "$work/previous.app" ]]; then rm -rf -- "$work/previous.app"; fi
