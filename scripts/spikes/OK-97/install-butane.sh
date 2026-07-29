#!/bin/sh
set -eu

version="v0.28.0"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
tool_dir="$root/docs/spikes/OK-97/.tools"
destination="$tool_dir/butane-$version"

if [ -n "${BUTANE_BIN:-}" ]; then
  if [ ! -x "$BUTANE_BIN" ]; then
    echo "ERROR: BUTANE_BIN is not executable: $BUTANE_BIN" >&2
    exit 2
  fi
  "$BUTANE_BIN" --version
  exit 0
fi

system=$(uname -s)
machine=$(uname -m)

case "$system/$machine" in
  Darwin/x86_64)
    asset="butane-x86_64-apple-darwin"
    checksum="6760b52f4b01f7339f43b110655953801eead9e14d743ed67b03bb5b59a7a6fe"
    ;;
  Darwin/arm64)
    asset="butane-aarch64-apple-darwin"
    checksum="9ecf7e2327510753bc614d4cec89ac58c465b9067c2eb1a2c8dd31cc00fdcca3"
    ;;
  Linux/x86_64)
    asset="butane-x86_64-unknown-linux-gnu"
    checksum="fa86c68df30eadfdfe115a204c269931d5b0615f245e05299c8531d0ae2e55d3"
    ;;
  Linux/aarch64 | Linux/arm64)
    asset="butane-aarch64-unknown-linux-gnu"
    checksum="4c6d6dea689e7a4622eb3f48435819be2af48b9a62abecf282ae66d2444689a1"
    ;;
  *)
    echo "ERROR: unsupported Butane host platform: $system/$machine" >&2
    echo "Set BUTANE_BIN to a checksum-verified Butane $version binary." >&2
    exit 2
    ;;
esac

verify() {
  file=$1
  if command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$file" | awk '{print $1}')
  elif command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$file" | awk '{print $1}')
  else
    echo "ERROR: shasum or sha256sum is required" >&2
    exit 2
  fi
  [ "$actual" = "$checksum" ]
}

mkdir -p "$tool_dir"

if [ -f "$destination" ] && verify "$destination"; then
  chmod +x "$destination"
  printf 'PASS cached Butane %s sha256:%s\n' "$version" "$checksum"
  exit 0
fi

temporary="$destination.download.$$"
trap 'rm -f "$temporary"' EXIT HUP INT TERM
url="https://github.com/coreos/butane/releases/download/$version/$asset"

echo "Downloading pinned Butane $version for $system/$machine..."
curl -fL "$url" -o "$temporary"

if ! verify "$temporary"; then
  echo "ERROR: checksum mismatch for $asset" >&2
  exit 1
fi

chmod +x "$temporary"
mv "$temporary" "$destination"
trap - EXIT HUP INT TERM
printf 'PASS installed Butane %s sha256:%s\n' "$version" "$checksum"
