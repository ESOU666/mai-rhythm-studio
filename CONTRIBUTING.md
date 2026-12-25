# 开发与测试 · Contributing

感谢提交可复现的问题和修复。请勿上传私人目录、歌曲、曲绘、游戏贴图、音效、未取得许可的谱面或成片。最小复现可用一小段自己编写的 Simai。Remove private paths and use original minimal examples. Do not attach commercial media or game assets.

## 构建 · Build

Use a native Apple Silicon terminal with Apple Command Line Tools. The full desktop build uses the Python executable supplied at `/usr/bin/python3`, a local virtual environment and Swift. Check the tools with `xcrun --find swiftc` and `/usr/bin/python3 -V`. This release was tested on macOS 15.5, arm64, Python 3.9.6. The Swift compiler targets macOS 13. The published app requires macOS 14 or later for the included native dependencies.

```sh
bash 准备环境.command
.venv/bin/python tools/check_public.py
bash tools/test_mac.sh
```

在项目根目录运行。首条命令会从 PyPI 安装 [Python 依赖](requirements.txt)，从 NuGet 还原[锁定的 NativeAOT 包](majdata/packages.lock.json)，构建 MajdataFrames 与 MaiTempo，运行 Python 测试，最后本地签名应用。先在预备目录验证应用，再替换同项目旧版本。首次使用向导仅在你选择目录后建立曲库。

The build uses the exact SDK in [global.json](global.json). If unavailable, [tools/dotnet-sdk.sh](tools/dotnet-sdk.sh) fetches the osx-arm64 tarball, checks its digest against the value pinned from the [Microsoft release manifest](https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/10.0/releases.json), and installs it under `~/Library/Caches/MaiRhythmStudio`. Set `MAI_SDK_CACHE` to an absolute path to override the cache. Keep the SDK version, hash and package lock in sync. If a download fails, retry on a connection with access to PyPI, NuGet and Microsoft, or install the [matching SDK](https://dotnet.microsoft.com/download/dotnet/10.0) yourself.

For a development rebuild with the correct SDK on PATH and the Python environment already prepared, run the following from the repository root.

```sh
.venv/bin/python majdata/build.py
.venv/bin/python studio/native/tempo/build.py
.venv/bin/python -m unittest discover -s tests -q
bash mac/build.sh
```

Set `STUDIO_APP` to an absolute path ending in .app to stage a separate build. For instance, `STUDIO_APP="$PWD/dist/Test.app" bash mac/build.sh`. The regular build excludes private resources even if your working directory contains them. Never store user data inside an app bundle.

## 测试范围 · Test coverage

- [Python](tests/) exercises notation, clock and motion, rendering, playback, compressed song import, mixing, exports and packaging. The public suite generates geometry and PCM in temporary directories. Two additional tests verify the exact local fallback kit only if present.
- [Packaged engine](tools/check_public.py) checks signing, chart metadata, ADX, both layouts, external samples and exported frame counts. It runs the Python interpreter and dependencies used by the app.
- [Mac tests](tools/test_mac.sh) cover library configuration, missing-resource recovery, parser warnings, file destinations, keyboard controls and playback. For setup tests on CI without an audio device, use `MAI_SETUP_ONLY=1 bash tools/test_mac.sh`. Run the complete version locally for player changes.
- [CI](.github/workflows/macos.yml) builds from the checked-out source on Apple Silicon. It does not upload an app or publish a release.

## 参与开发 · Pull requests

Describe the failure or user need, the change and what you tested. For visual or timing changes include the layout, chart time, resolution, speed and target frame rate. Add a regression test whenever possible. Keep imported source snapshots byte-identical and document upstream changes. Contributions to the project code use [GPL-3.0-only](LICENSE). Preserve separate notices in [THIRD_PARTY.md](THIRD_PARTY.md).

## 维护者发布检查 · Release builds

1. Update VERSION, the Python version, the Mac bundle version, both READMEs and CHANGELOG. Review the staged paths and any material added in the history.
2. Commit only the standalone repository. Review `git status --short` and `git log --stat`. The source audit checks HEAD, not uncommitted edits.
3. In a fresh clone run the build, public tests and local transport tests above. Check imports with an empty library and externally supplied resources.
4. Run `/usr/bin/python3 tools/pack_source.py` to audit the committed tree or supply a new output such as `dist/source.zip`. It uses git archive and rejects unexpected entries. Inspect the archive before distribution.
5. Use a version tag on the tested commit. The local ad hoc signature does not provide Developer ID signing or notarization. Do not upload a personal app, local library or backup ZIP.

### Rebuild the release app

Use a clean checkout and the Apple Command Line Tools Python 3.9 interpreter. The release bundles its own offline FFmpeg command. To build it from the companion codec source archive, extract the archive and set `MAI_RELEASE_MEDIA` to the directory containing `codec-source`. Alternatively, use a new staging directory to download the pinned source archives.

```sh
export MAI_RELEASE_MEDIA="$(mktemp -d)"
source_script="$PWD/tools/build_ffmpeg.sh"
(cd "$MAI_RELEASE_MEDIA" && bash "$source_script")
bash 准备环境.command
.venv/bin/python tools/check_public.py
bash tools/test_mac.sh
```

For an offline codec rebuild, set `MAI_RELEASE_MEDIA` in the first command to the extracted folder instead of creating a temporary directory. The script verifies SHA-256 hashes before compiling. Bundle the three input archives and `tools/build_ffmpeg.sh` alongside the corresponding project source on the same release page. Archive the clean app with executable permissions intact. Verify the signature and repeat the packaged engine test after extraction. Check the final archives for private files and publish SHA-256 digests.
