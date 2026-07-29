#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
adoption="$root/docs/adoption/OK-125"
spike="$root/docs/spikes/OK-97"
source_image="$spike/.tools/flatcar-4593.2.4-amd64/flatcar_production_qemu_image.img"
source_signature="$source_image.sig"
signing_key="$spike/.tools/flatcar-4593.2.4-amd64/Flatcar_Image_Signing_Key.asc"
butane="$spike/.tools/butane-v0.28.0"
out="$adoption/.evidence/update-key"
ignition="$out/ignition.json"
scratch="$out/flatcar-update-key.img"
serial_log="$out/serial.log"
extracted_key="$out/update-payload-key.pub.pem"
gnupg_home="$out/gnupg"
qemu_pid=""

cleanup() {
  if [ -n "$qemu_pid" ] && kill -0 "$qemu_pid" 2>/dev/null; then
    kill "$qemu_pid" 2>/dev/null || true
    wait "$qemu_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT HUP INT TERM

for command_name in qemu-system-x86_64 gpg openssl; do
  command -v "$command_name" >/dev/null 2>&1 || {
    echo "ERROR: $command_name is required" >&2
    exit 2
  }
done

if [ ! -x "$butane" ]; then
  echo "ERROR: run 'make ok97-tools' first" >&2
  exit 2
fi
for required in "$source_image" "$source_signature" "$signing_key"; do
  if [ ! -f "$required" ]; then
    echo "ERROR: run 'make ok97-runtime-tools' first" >&2
    exit 2
  fi
done

mkdir -p "$out" "$gnupg_home"
chmod 0700 "$gnupg_home"
GNUPGHOME="$gnupg_home" gpg --batch --import "$signing_key" >/dev/null 2>&1
GNUPGHOME="$gnupg_home" gpg --batch --verify \
  "$source_signature" "$source_image"

"$butane" --strict --pretty \
  < "$adoption/fixtures/update-key-provenance.bu" > "$ignition"

if cp -c "$source_image" "$scratch" 2>/dev/null; then
  :
else
  cp "$source_image" "$scratch"
fi

case "$(uname -s)" in
  Darwin)
    accelerator="tcg"
    cpu="max"
    ;;
  Linux)
    if [ -r /dev/kvm ]; then
      accelerator="kvm"
      cpu="host"
    else
      accelerator="tcg"
      cpu="max"
    fi
    ;;
  *)
    echo "ERROR: unsupported QEMU host: $(uname -s)" >&2
    exit 2
    ;;
esac

: > "$serial_log"
qemu-system-x86_64 \
  -name ok125-update-key-provenance \
  -machine "q35,accel=$accelerator" \
  -cpu "$cpu" \
  -smp 2 \
  -m 2048 \
  -drive "if=none,id=flatcar,file=$scratch,format=qcow2" \
  -device virtio-blk-pci,drive=flatcar,bootindex=1 \
  -fw_cfg "name=opt/org.flatcar-linux/config,file=$ignition" \
  -object rng-random,filename=/dev/urandom,id=rng0 \
  -device virtio-rng-pci,rng=rng0 \
  -nographic \
  -monitor none \
  > "$serial_log" 2>&1 &
qemu_pid=$!

attempt=0
while [ "$attempt" -lt 240 ]; do
  if grep -q "OK125_UPDATE_KEY_END" "$serial_log"; then
    break
  fi
  if ! kill -0 "$qemu_pid" 2>/dev/null; then
    break
  fi
  attempt=$((attempt + 1))
  sleep 1
done

if ! grep -q "OK125_UPDATE_KEY_END" "$serial_log"; then
  echo "ERROR: Flatcar guest did not emit the update key" >&2
  tail -n 80 "$serial_log" >&2
  exit 1
fi

awk '
  /OK125_UPDATE_KEY_BEGIN/ { capture=1; next }
  /OK125_UPDATE_KEY_END/ { capture=0; exit }
  capture { print }
' "$serial_log" | tr -d '\r' > "$extracted_key"

openssl pkey -pubin -in "$extracted_key" -noout
key_sha256=$(openssl dgst -sha256 "$extracted_key" | awk '{print $NF}')

printf 'PASS update key extracted from signed Flatcar 4593.2.4 image\n'
printf 'KEY_SHA256 %s\n' "$key_sha256"
printf 'EVIDENCE %s\n' "$out"
