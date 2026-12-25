#!/bin/bash
# Rebuild the separate FFmpeg command bundled in the macOS arm64 release.
# Run in a staging directory. Pass an existing archive directory to build offline.
set -euo pipefail
[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] || exit 1
archives="${1:-$PWD/codec-source}"
mkdir -p "$archives"
archives="$(cd "$archives" && pwd)"
fetch() {
    local file="$archives/$1"
    if [[ ! -f "$file" ]]; then
        curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 "$2" -o "$file"
    fi
    echo "$3  $file" | shasum -a 256 -c -
}
fetch ffmpeg-7.1.6.tar.xz https://ffmpeg.org/releases/ffmpeg-7.1.6.tar.xz \
    d1406dea139dba8b99409d78222272fe25fe30cc5dad7e11c70874f45e4ed17f
fetch x264-c24e06c.tar.gz https://codeload.github.com/mirror/x264/tar.gz/c24e06c2e184345ceb33eb20a15d1024d9fd3497 \
    090d730e867fc63631782a1287974635d1237d0fa7c6fd1d09fd543620a56689
fetch pkgconf-2.4.3.tar.xz https://distfiles.dereferenced.org/pkgconf/pkgconf-2.4.3.tar.xz \
    51203d99ed573fa7344bf07ca626f10c7cc094e0846ac4aa0023bd0c83c25a41

out="$PWD/ffmpeg"
[[ ! -e "$out" ]] || { echo "Output already exists: $out" >&2; exit 1; }
work=$(mktemp -d /tmp/mai-codecs.XXXXXXXX)
trap 'rm -r "$work"' EXIT
cd "$work"
export PATH="$work/prefix/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export MACOSX_DEPLOYMENT_TARGET=14.0 PKG_CONFIG_LIBDIR="$work/prefix/lib/pkgconfig"
unset PKG_CONFIG_PATH CFLAGS LDFLAGS CPPFLAGS
# pkgconf treats its own prefix as a system path, but clang needs explicit flags.
export PKG_CONFIG_ALLOW_SYSTEM_CFLAGS=1 PKG_CONFIG_ALLOW_SYSTEM_LIBS=1
jobs="${JOBS:-8}"
tar xf "$archives/pkgconf-2.4.3.tar.xz"
(cd pkgconf-2.4.3 && ./configure --prefix="$work/prefix" --disable-shared --enable-static && make -j"$jobs" && make install)
ln -sf pkgconf "$work/prefix/bin/pkg-config"
tar xf "$archives/x264-c24e06c.tar.gz"
(cd x264-* && ./configure --prefix="$work/prefix" --disable-cli --disable-opencl --enable-static --enable-pic && make -j"$jobs" && make install)
pkg-config --static --modversion x264
pkg-config --static --cflags --libs x264
tar xf "$archives/ffmpeg-7.1.6.tar.xz"
cd ffmpeg-7.1.6
./configure --disable-autodetect --disable-network --disable-debug --disable-doc \
    --disable-ffplay --disable-ffprobe --enable-gpl --enable-libx264 --enable-zlib \
    --enable-static --disable-shared --pkg-config-flags=--static
make -j"$jobs" ffmpeg
codesign --force --sign - ffmpeg
codesign --verify --strict ffmpeg
./ffmpeg -version
cp ffmpeg "$out"
