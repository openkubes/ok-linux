#!/bin/sh
set -eu

version="4593.2.4"
architecture="amd64"
primary_fingerprint="F88CFEDEFF29A5B4D9523864E25D9AED0593B34A"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
tool_dir="$spike/.tools/flatcar-$version-$architecture"
evidence_dir="$spike/.evidence"
image="$tool_dir/flatcar_production_qemu_image.img"
signature="$image.sig"
key="$tool_dir/Flatcar_Image_Signing_Key.asc"
base_url="https://stable.release.flatcar-linux.net/$architecture-usr/$version"
key_url="https://www.flatcar.org/security/image-signing-key/Flatcar_Image_Signing_Key.asc"

if [ "$(uname -m)" != "x86_64" ]; then
  echo "ERROR: the pinned QEMU smoke image requires an x86_64 host" >&2
  exit 2
fi

command -v curl >/dev/null 2>&1 || {
  echo "ERROR: curl is required" >&2
  exit 2
}
command -v gpg >/dev/null 2>&1 || {
  echo "ERROR: gpg is required" >&2
  exit 2
}

mkdir -p "$tool_dir" "$evidence_dir"
gnupg_home="$evidence_dir/gnupg"
mkdir -p "$gnupg_home"
chmod 0700 "$gnupg_home"

download() {
  url=$1
  destination=$2
  temporary="$destination.part"
  curl -fL -C - "$url" -o "$temporary"
  mv "$temporary" "$destination"
}

if [ ! -f "$key" ]; then
  download "$key_url" "$key"
fi

observed_fingerprint=$(
  GNUPGHOME="$gnupg_home" gpg --batch --show-keys --with-colons "$key" |
    awk -F: '$1 == "fpr" { print $10; exit }'
)
if [ "$observed_fingerprint" != "$primary_fingerprint" ]; then
  echo "ERROR: unexpected Flatcar signing-key fingerprint" >&2
  echo "Expected: $primary_fingerprint" >&2
  echo "Observed: $observed_fingerprint" >&2
  exit 1
fi

if [ ! -f "$image" ]; then
  download "$base_url/flatcar_production_qemu_image.img" "$image"
fi
if [ ! -f "$signature" ]; then
  download "$base_url/flatcar_production_qemu_image.img.sig" "$signature"
fi

GNUPGHOME="$gnupg_home" gpg --batch --import "$key" >/dev/null 2>&1
GNUPGHOME="$gnupg_home" gpg --batch --verify "$signature" "$image"

if command -v shasum >/dev/null 2>&1; then
  image_sha256=$(shasum -a 256 "$image" | awk '{print $1}')
else
  image_sha256=$(sha256sum "$image" | awk '{print $1}')
fi
printf '%s\n' "$image_sha256" > "$tool_dir/image.sha256"
printf 'PASS Flatcar %s image signature; sha256:%s\n' "$version" "$image_sha256"
