#!/bin/sh
set -eu

version="v3.0.6"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
tool_dir="$root/docs/adoption/OK-125/.tools"

system=$(uname -s)
machine=$(uname -m)

case "$system/$machine" in
  Darwin/x86_64)
    platform="darwin-amd64"
    checksum="4c3e7af8372d3ca3296e62fa56f23fcbb5721cc6ac1827900d398f110d7cd280"
    ;;
  Darwin/arm64)
    platform="darwin-arm64"
    checksum="5fadd012ae6381a6a29ff86a7d39aa873878852f1073fc90b15995961ecfb084"
    ;;
  Linux/x86_64)
    platform="linux-amd64"
    checksum="c956e5dfcac53d52bcf058360d579472f0c1d2d9b69f55209e256fe7783f4c74"
    ;;
  Linux/aarch64 | Linux/arm64)
    platform="linux-arm64"
    checksum="bedac92e8c3729864e13d4a17048007cfafa79d5deca993a43a90ffe018ef2b8"
    ;;
  *)
    echo "ERROR: unsupported cosign host platform: $system/$machine" >&2
    exit 2
    ;;
esac

destination="$tool_dir/cosign-$version-$platform"

sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    echo "ERROR: shasum or sha256sum is required" >&2
    exit 2
  fi
}

verify() {
  [ -f "$1" ] && [ "$(sha256 "$1")" = "$checksum" ]
}

mkdir -p "$tool_dir"

if [ -n "${COSIGN_BIN:-}" ]; then
  if ! verify "$COSIGN_BIN"; then
    echo "ERROR: COSIGN_BIN does not match pinned cosign $version for $platform" >&2
    exit 1
  fi
  "$COSIGN_BIN" version
  exit 0
fi

if verify "$destination"; then
  chmod +x "$destination"
  printf 'PASS cached cosign %s %s sha256:%s\n' \
    "$version" "$platform" "$checksum"
  exit 0
fi

command -v curl >/dev/null 2>&1 || {
  echo "ERROR: curl is required" >&2
  exit 2
}

temporary="$destination.download.$$"
trap 'rm -f "$temporary"' EXIT HUP INT TERM
url="https://github.com/sigstore/cosign/releases/download/$version/cosign-$platform"

echo "Downloading pinned cosign $version for $platform..."
curl -fL "$url" -o "$temporary"

if ! verify "$temporary"; then
  echo "ERROR: checksum mismatch for cosign-$platform" >&2
  exit 1
fi

chmod +x "$temporary"
mv "$temporary" "$destination"
trap - EXIT HUP INT TERM
printf 'PASS installed cosign %s %s sha256:%s\n' \
  "$version" "$platform" "$checksum"
