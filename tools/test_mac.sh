#!/bin/bash
# Run after the normal build. Set MAI_SETUP_ONLY=1 for machines without audio output.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/mai-check.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
swift=(swiftc -parse-as-library -module-cache-path "${CLANG_MODULE_CACHE_PATH:-$work/cache}" -target "$(uname -m)-apple-macosx13.0" -sdk "$(xcrun --show-sdk-path)")
"${swift[@]}" mac/Library.swift tests/VideoDestinationTests.swift -o "$work/paths"
"$work/paths"
"${swift[@]}" -import-objc-header mac/Shared.h tests/PreviewTransportTests.swift mac/Studio.swift mac/Practice.swift mac/Library.swift mac/Live.swift mac/PreviewView.swift -o "$work/preview"
.venv/bin/python -B tests/fixtures/media.py "$work/library"
MAI_TEST_LIBRARY="$work/library" "$work/preview" "${STUDIO_APP:-$PWD/Mai Rhythm Studio.app}"
