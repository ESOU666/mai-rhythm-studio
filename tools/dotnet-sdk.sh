#!/bin/bash
# Sourced by the macOS bootstrap. Use the matching installed SDK when possible.
# Checksums come from the Microsoft .NET 10 release manifest.
version=$(/usr/bin/python3 -c 'import json; print(json.load(open("global.json"))["sdk"]["version"])')
if command -v dotnet >/dev/null && [[ "$(dotnet --version 2>/dev/null)" == "$version" ]]; then
    return 0
fi
if [[ "$version" != "10.0.405" ]]; then
    echo "Update the .NET version and SHA-512 in tools/dotnet-sdk.sh together." >&2
    exit 1
fi
hash=4930fde3d05c805ea811953d18fdad639dc5b06d865a24a5cbfa19552ec136b5cd30795d73c9cac5df4ec7e3f8c9236df154d2edb3ee3adbee0156f674cf4543
cache="${MAI_SDK_CACHE:-$HOME/Library/Caches/MaiRhythmStudio}"
export DOTNET_ROOT="$cache/dotnet-$version"
if [[ ! -x "$DOTNET_ROOT/dotnet" ]]; then
    echo "正在下载 Microsoft .NET SDK $version (osx-arm64) 到用户缓存。"
    mkdir -p "$cache"
    (
        tmp=$(mktemp -d "$cache/sdk.XXXXXXXX")
        trap 'rm -rf -- "$tmp"' EXIT
        cd "$tmp"
        /usr/bin/curl --proto '=https' --proto-redir '=https' --retry 3 -fLsS \
          "https://builds.dotnet.microsoft.com/dotnet/Sdk/$version/dotnet-sdk-$version-osx-arm64.tar.gz" -o sdk.tar.gz
        echo "$hash  sdk.tar.gz" | /usr/bin/shasum -a 512 --check
        mkdir sdk
        /usr/bin/tar -xzf sdk.tar.gz -C sdk
        if [[ -e "$DOTNET_ROOT" ]]; then
            echo "SDK cache exists but is incomplete. Check $DOTNET_ROOT" >&2
            exit 1
        fi
        mv sdk "$DOTNET_ROOT"
    )
fi
export PATH="$DOTNET_ROOT:$PATH"
[[ "$(dotnet --version)" == "$version" ]] || exit 1
