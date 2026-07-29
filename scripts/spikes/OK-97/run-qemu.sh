#!/bin/sh
set -eu

version="4593.2.4"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
tool_dir="$spike/.tools/flatcar-$version-amd64"
out="$spike/.evidence/runtime-qemu"
source_image="$tool_dir/flatcar_production_qemu_image.img"
image_sha256=$(cat "$tool_dir/image.sha256")
butane="$spike/.tools/butane-v0.28.0"
ignition="$out/ignition.json"
scratch="$out/flatcar-runtime.img"
serial_log="$out/serial.log"
result="$out/result.json"
qemu_pid=""

cleanup() {
  if [ -n "$qemu_pid" ] && kill -0 "$qemu_pid" 2>/dev/null; then
    kill "$qemu_pid" 2>/dev/null || true
    wait "$qemu_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT HUP INT TERM

command -v qemu-system-x86_64 >/dev/null 2>&1 || {
  echo "ERROR: qemu-system-x86_64 is required" >&2
  exit 2
}
if [ ! -x "$butane" ]; then
  echo "ERROR: run 'make ok97-tools' first" >&2
  exit 2
fi
if [ ! -f "$source_image" ]; then
  echo "ERROR: run 'make ok97-runtime-tools' first" >&2
  exit 2
fi

mkdir -p "$out"
"$butane" --strict --pretty < "$spike/fixtures/runtime-smoke.bu" > "$ignition"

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
  -name ok97-flatcar-runtime \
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
  if grep -q "OK97_RUNTIME_PASS" "$serial_log"; then
    break
  fi
  if ! kill -0 "$qemu_pid" 2>/dev/null; then
    break
  fi
  attempt=$((attempt + 1))
  sleep 1
done

if ! grep -q "OK97_RUNTIME_PASS" "$serial_log"; then
  printf '{\n  "schema_version": 1,\n  "suite": "OK-97-runtime-qemu",\n  "status": "FAIL"\n}\n' > "$result"
  echo "FAIL: QEMU guest did not emit OK97_RUNTIME_PASS" >&2
  tail -n 80 "$serial_log" >&2
  exit 1
fi

shutdown_attempt=0
while kill -0 "$qemu_pid" 2>/dev/null && [ "$shutdown_attempt" -lt 30 ]; do
  shutdown_attempt=$((shutdown_attempt + 1))
  sleep 1
done
cleanup
qemu_pid=""

if command -v shasum >/dev/null 2>&1; then
  ignition_sha256=$(shasum -a 256 "$ignition" | awk '{print $1}')
else
  ignition_sha256=$(sha256sum "$ignition" | awk '{print $1}')
fi
printf '{\n  "schema_version": 1,\n  "suite": "OK-97-runtime-qemu",\n  "status": "PASS",\n  "flatcar_version": "%s",\n  "image_sha256": "%s",\n  "ignition_sha256": "%s",\n  "ssh_transport_configured": false,\n  "evidence_marker": "OK97_RUNTIME_PASS"\n}\n' \
  "$version" "$image_sha256" "$ignition_sha256" > "$result"

printf 'PASS Flatcar %s QEMU boot without SSH transport\n' "$version"
printf 'Evidence: %s\n' "$result"
