#!/bin/sh
set -eu

source_version="4593.2.3"
target_version="4593.2.4"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
tool_dir="$spike/.tools/flatcar-update-$source_version-to-$target_version-amd64"
out="$spike/.evidence/update-rollback"
source_image="$tool_dir/flatcar_production_qemu_image-$source_version.img"
payload="$tool_dir/flatcar_production_update-$target_version.gz"
oem_extension="$tool_dir/oem-qemu-$target_version.gz"
source_sha256=$(cat "$tool_dir/source-image.sha256")
payload_sha256=$(cat "$tool_dir/update-payload.sha256")
oem_extension_sha256=$(cat "$tool_dir/oem-qemu.sha256")
butane="$spike/.tools/butane-v0.28.0"
ignition="$out/ignition.json"
media="$out/payload-media"
result="$out/result.json"
qemu_pid=""
case_timeout_seconds="${OK97_CASE_TIMEOUT_SECONDS:-900}"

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
if [ ! -f "$source_image" ] || [ ! -f "$payload" ] || [ ! -f "$oem_extension" ]; then
  echo "ERROR: run 'make ok97-update-tools' first" >&2
  exit 2
fi

mkdir -p "$out" "$media"
"$butane" --strict --pretty < "$spike/fixtures/update-runtime.bu" > "$ignition"
rm -f "$media/flatcar_production_update.gz" "$media/oem-qemu.gz" "$media/FAILURE"
if ln "$payload" "$media/flatcar_production_update.gz" 2>/dev/null; then
  :
else
  cp "$payload" "$media/flatcar_production_update.gz"
fi
if ln "$oem_extension" "$media/oem-qemu.gz" 2>/dev/null; then
  :
else
  cp "$oem_extension" "$media/oem-qemu.gz"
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

require_ordered_markers() {
  serial_log=$1
  shift
  previous_line=0
  for marker in "$@"; do
    line=$(
      awk -v marker="$marker" '
        {
          sub(/\r$/, "")
          if ($0 == marker) {
            count += 1
            line = NR
          }
        }
        END {
          if (count != 1) {
            exit 1
          }
          print line
        }
      ' "$serial_log"
    ) || {
      echo "ERROR: expected exactly one serial marker: $marker" >&2
      return 1
    }
    if [ "$line" -le "$previous_line" ]; then
      echo "ERROR: out-of-order serial marker: $marker" >&2
      return 1
    fi
    previous_line=$line
  done
}

run_case() {
  mode=$1
  final_marker=$2
  scratch="$out/$mode.img"
  serial_log="$out/$mode-serial.log"

  if cp -c "$source_image" "$scratch" 2>/dev/null; then
    :
  else
    cp "$source_image" "$scratch"
  fi
  rm -f "$media/FAILURE"
  if [ "$mode" = "failure" ]; then
    : > "$media/FAILURE"
  fi
  : > "$serial_log"
  printf 'RUN %s: timeout=%ss, serial=%s\n' \
    "$mode" "$case_timeout_seconds" "$serial_log"

  qemu-system-x86_64 \
    -name "ok97-flatcar-update-$mode" \
    -machine "q35,accel=$accelerator" \
    -cpu "$cpu" \
    -smp 2 \
    -m 2048 \
    -drive "if=none,id=flatcar,file=$scratch,format=qcow2" \
    -device virtio-blk-pci,drive=flatcar,bootindex=1 \
    -drive "if=none,id=payload,file=fat:ro:$media,format=raw,readonly=on" \
    -device virtio-blk-pci,drive=payload,serial=ok97payload \
    -fw_cfg "name=opt/org.flatcar-linux/config,file=$ignition" \
    -object rng-random,filename=/dev/urandom,id=rng0 \
    -device virtio-rng-pci,rng=rng0 \
    -nic none \
    -nographic \
    -monitor none \
    > "$serial_log" 2>&1 &
  qemu_pid=$!

  attempt=0
  while [ "$attempt" -lt "$case_timeout_seconds" ]; do
    if grep -q "$final_marker" "$serial_log"; then
      break
    fi
    if ! kill -0 "$qemu_pid" 2>/dev/null; then
      break
    fi
    attempt=$((attempt + 1))
    if [ $((attempt % 30)) -eq 0 ]; then
      progress=$(grep -a 'OK97_' "$serial_log" | tail -n 1 | tr -d '\r' || true)
      if [ -n "$progress" ]; then
        printf 'WAIT %s %ss: %s\n' "$mode" "$attempt" "$progress"
      else
        printf 'WAIT %s %ss: guest booting\n' "$mode" "$attempt"
      fi
    fi
    sleep 1
  done

  if ! grep -q "$final_marker" "$serial_log"; then
    echo "FAIL: $mode run did not emit $final_marker" >&2
    tail -n 120 "$serial_log" >&2
    return 1
  fi

  shutdown_attempt=0
  while kill -0 "$qemu_pid" 2>/dev/null && [ "$shutdown_attempt" -lt 30 ]; do
    shutdown_attempt=$((shutdown_attempt + 1))
    sleep 1
  done
  cleanup
  qemu_pid=""

  grep -q "source_version=$source_version" "$serial_log"
  grep -q "source_active=/dev/vda3" "$serial_log"
  grep -q "OK97_UPDATE_STAGED" "$serial_log"
  grep -q "UPDATE_STATUS_UPDATED_NEED_REBOOT" "$serial_log"

  if [ "$mode" = "healthy" ]; then
    require_ordered_markers "$serial_log" \
      OK97_UPDATE_SOURCE_BEGIN \
      OK97_UPDATE_STAGED \
      OK97_UPDATE_HEALTHY_TARGET_PENDING \
      OK97_UPDATE_HEALTHY_TARGET \
      OK97_UPDATE_HEALTHY_PASS
    grep -q "target_version=$target_version" "$serial_log"
    grep -q "target_active=/dev/vda4" "$serial_log"
    grep -q "target_usr_b=.*successful=1" "$serial_log"
  else
    require_ordered_markers "$serial_log" \
      OK97_UPDATE_SOURCE_BEGIN \
      OK97_UPDATE_STAGED \
      OK97_UPDATE_FAILURE_TARGET \
      OK97_UPDATE_ROLLBACK_SOURCE \
      OK97_UPDATE_ROLLBACK_PASS
    grep -q "failure_target_version=$target_version" "$serial_log"
    grep -q "failure_target_active=/dev/vda4" "$serial_log"
    grep -q "failure_target_usr_b=.*successful=0" "$serial_log"
    grep -q "rollback_version=$source_version" "$serial_log"
    grep -q "rollback_active=/dev/vda3" "$serial_log"
  fi
}

if ! run_case healthy OK97_UPDATE_HEALTHY_PASS; then
  printf '{\n  "schema_version": 1,\n  "suite": "OK-97-update-rollback",\n  "status": "FAIL",\n  "failed_case": "healthy"\n}\n' > "$result"
  exit 1
fi
if ! run_case failure OK97_UPDATE_ROLLBACK_PASS; then
  printf '{\n  "schema_version": 1,\n  "suite": "OK-97-update-rollback",\n  "status": "FAIL",\n  "failed_case": "failure"\n}\n' > "$result"
  exit 1
fi

if command -v shasum >/dev/null 2>&1; then
  ignition_sha256=$(shasum -a 256 "$ignition" | awk '{print $1}')
else
  ignition_sha256=$(sha256sum "$ignition" | awk '{print $1}')
fi
printf '{\n  "schema_version": 1,\n  "suite": "OK-97-update-rollback",\n  "status": "PASS",\n  "source_version": "%s",\n  "target_version": "%s",\n  "source_image_sha256": "%s",\n  "update_payload_sha256": "%s",\n  "oem_extension": "qemu",\n  "oem_extension_sha256": "%s",\n  "ignition_sha256": "%s",\n  "ssh_transport_configured": false,\n  "healthy_marker": "OK97_UPDATE_HEALTHY_PASS",\n  "rollback_marker": "OK97_UPDATE_ROLLBACK_PASS"\n}\n' \
  "$source_version" "$target_version" "$source_sha256" "$payload_sha256" "$oem_extension_sha256" \
  "$ignition_sha256" > "$result"

printf 'PASS Flatcar %s -> %s atomic update and automatic rollback\n' \
  "$source_version" "$target_version"
printf 'Evidence: %s\n' "$result"
