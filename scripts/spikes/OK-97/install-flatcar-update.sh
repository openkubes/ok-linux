#!/bin/sh
set -eu

source_version="4593.2.3"
target_version="4593.2.4"
architecture="amd64"
primary_fingerprint="F88CFEDEFF29A5B4D9523864E25D9AED0593B34A"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
tool_dir="$spike/.tools/flatcar-update-$source_version-to-$target_version-$architecture"
evidence_dir="$spike/.evidence"
source_image="$tool_dir/flatcar_production_qemu_image-$source_version.img"
source_signature="$source_image.sig"
kubevirt_source_image="$tool_dir/flatcar_production_kubevirt_image-$source_version.qcow2"
kubevirt_source_signature="$kubevirt_source_image.sig"
payload="$tool_dir/flatcar_production_update-$target_version.gz"
oem_extension="$tool_dir/oem-qemu-$target_version.gz"
oem_kubevirt_extension="$tool_dir/oem-kubevirt-$target_version.gz"
key="$tool_dir/Flatcar_Image_Signing_Key.asc"
source_url="https://stable.release.flatcar-linux.net/$architecture-usr/$source_version"
payload_url="https://update.release.flatcar-linux.net/$architecture-usr/$target_version"
key_url="https://www.flatcar.org/security/image-signing-key/Flatcar_Image_Signing_Key.asc"

command -v curl >/dev/null 2>&1 || {
  echo "ERROR: curl is required" >&2
  exit 2
}
command -v gpg >/dev/null 2>&1 || {
  echo "ERROR: gpg is required" >&2
  exit 2
}

mkdir -p "$tool_dir" "$evidence_dir"
gnupg_home="$evidence_dir/gnupg-update"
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

if [ ! -f "$source_image" ]; then
  download "$source_url/flatcar_production_qemu_image.img" "$source_image"
fi
if [ ! -f "$source_signature" ]; then
  download "$source_url/flatcar_production_qemu_image.img.sig" "$source_signature"
fi
if [ ! -f "$kubevirt_source_image" ]; then
  download "$source_url/flatcar_production_kubevirt_image.qcow2" "$kubevirt_source_image"
fi
if [ ! -f "$kubevirt_source_signature" ]; then
  download "$source_url/flatcar_production_kubevirt_image.qcow2.sig" "$kubevirt_source_signature"
fi
if [ ! -f "$payload" ]; then
  download "$payload_url/flatcar_production_update.gz" "$payload"
fi
if [ ! -f "$oem_extension" ]; then
  download "$payload_url/oem-qemu.gz" "$oem_extension"
fi
if [ ! -f "$oem_kubevirt_extension" ]; then
  download "$payload_url/oem-kubevirt.gz" "$oem_kubevirt_extension"
fi

GNUPGHOME="$gnupg_home" gpg --batch --import "$key" >/dev/null 2>&1
GNUPGHOME="$gnupg_home" gpg --batch --verify "$source_signature" "$source_image"
GNUPGHOME="$gnupg_home" gpg --batch --verify \
  "$kubevirt_source_signature" "$kubevirt_source_image"

if command -v shasum >/dev/null 2>&1; then
  source_sha256=$(shasum -a 256 "$source_image" | awk '{print $1}')
  kubevirt_source_sha256=$(shasum -a 256 "$kubevirt_source_image" | awk '{print $1}')
  payload_sha256=$(shasum -a 256 "$payload" | awk '{print $1}')
  oem_extension_sha256=$(shasum -a 256 "$oem_extension" | awk '{print $1}')
  oem_kubevirt_extension_sha256=$(shasum -a 256 "$oem_kubevirt_extension" | awk '{print $1}')
else
  source_sha256=$(sha256sum "$source_image" | awk '{print $1}')
  kubevirt_source_sha256=$(sha256sum "$kubevirt_source_image" | awk '{print $1}')
  payload_sha256=$(sha256sum "$payload" | awk '{print $1}')
  oem_extension_sha256=$(sha256sum "$oem_extension" | awk '{print $1}')
  oem_kubevirt_extension_sha256=$(sha256sum "$oem_kubevirt_extension" | awk '{print $1}')
fi
printf '%s\n' "$source_sha256" > "$tool_dir/source-image.sha256"
printf '%s\n' "$kubevirt_source_sha256" > "$tool_dir/kubevirt-source-image.sha256"
printf '%s\n' "$payload_sha256" > "$tool_dir/update-payload.sha256"
printf '%s\n' "$oem_extension_sha256" > "$tool_dir/oem-qemu.sha256"
printf '%s\n' "$oem_kubevirt_extension_sha256" > "$tool_dir/oem-kubevirt.sha256"
printf 'PASS Flatcar %s source image signature; sha256:%s\n' \
  "$source_version" "$source_sha256"
printf 'PASS Flatcar %s KubeVirt source image signature; sha256:%s\n' \
  "$source_version" "$kubevirt_source_sha256"
printf 'PASS Flatcar %s offline update payload cached; sha256:%s\n' \
  "$target_version" "$payload_sha256"
printf 'PASS Flatcar %s QEMU OEM extension cached; sha256:%s\n' \
  "$target_version" "$oem_extension_sha256"
printf 'PASS Flatcar %s KubeVirt OEM extension cached; sha256:%s\n' \
  "$target_version" "$oem_kubevirt_extension_sha256"
printf 'NOTE payload and OEM-extension authenticity are enforced in-guest by flatcar-update/update_engine\n'
