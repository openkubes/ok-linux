#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
adoption="$root/docs/adoption/OK-125"
image="$adoption/.tools/golden-amd64/flatcar-4593.2.4-kubernetes-v1.34.1-amd64.qcow2"
golden_evidence="$adoption/.evidence/golden-image-amd64.json"
butane="$root/docs/spikes/OK-97/.tools/butane-v0.28.0"
out="$adoption/.evidence/golden-qemu"
ignition="$out/ignition.json"
config_drive_root="$out/configdrive"
config_drive_data="$config_drive_root/openstack/latest"
config_drive_iso="$out/configdrive.iso"
scratch="$out/golden-smoke.qcow2"
serial_log="$out/serial.log"
result="$out/result.json"
expected_image_sha256="49b72cf26d27d4747d6252c64582f17fdbd7d629993beebbcf997794333a978a"
timeout_seconds="${OK125_GOLDEN_QEMU_TIMEOUT_SECONDS:-600}"
qemu_pid=""

cleanup() {
  if [ -n "$qemu_pid" ] && kill -0 "$qemu_pid" 2>/dev/null; then
    kill "$qemu_pid" 2>/dev/null || true
    wait "$qemu_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT HUP INT TERM

for command_name in git python3 qemu-img qemu-system-x86_64; do
  command -v "$command_name" >/dev/null 2>&1 || {
    echo "ERROR: $command_name is required" >&2
    exit 2
  }
done
if [ ! -x "$butane" ]; then
  echo "ERROR: run 'make ok97-tools' first" >&2
  exit 2
fi
if [ ! -f "$image" ]; then
  echo "ERROR: run 'make ok125-golden-image' on the pinned Linux builder" >&2
  exit 2
fi
if [ ! -f "$golden_evidence" ]; then
  echo "ERROR: golden-image build evidence is missing" >&2
  exit 2
fi

source_commit=$(git -C "$root" rev-parse HEAD)
if [ -z "$(git -C "$root" status --porcelain --untracked-files=all)" ]; then
  source_clean=true
else
  source_clean=false
fi
if [ "$source_clean" != true ] && [ "${OK125_ALLOW_DIRTY:-}" != "1" ]; then
  echo "ERROR: golden-image boot evidence requires a clean worktree" >&2
  exit 2
fi
if [ "$source_clean" = true ]; then
  python3 - "$golden_evidence" "$source_commit" "$expected_image_sha256" <<'PY'
import json
import sys

path, commit, expected = sys.argv[1:]
with open(path, encoding="utf-8") as stream:
    evidence = json.load(stream)
if (
    evidence.get("status") != "PASS"
    or evidence.get("source_commit") != commit
    or evidence.get("worktree_clean") is not True
    or evidence.get("image", {}).get("sha256") != f"sha256:{expected}"
):
    raise SystemExit(
        "ERROR: clean golden-image build evidence for the current commit is required"
    )
PY
fi

if command -v shasum >/dev/null 2>&1; then
  image_sha256=$(shasum -a 256 "$image" | awk '{print $1}')
else
  image_sha256=$(sha256sum "$image" | awk '{print $1}')
fi
if [ "$image_sha256" != "$expected_image_sha256" ]; then
  echo "ERROR: golden image digest differs from the pinned candidate" >&2
  exit 1
fi

mkdir -p "$out"
"$butane" --strict --pretty \
  < "$adoption/fixtures/golden-image-smoke.bu" > "$ignition"
mkdir -p "$config_drive_data"
rm -f "$config_drive_data/user_data" \
  "$config_drive_data/meta_data.json" \
  "$config_drive_iso" \
  "$config_drive_iso.cdr"
cp "$ignition" "$config_drive_data/user_data"
printf '{"instance_id":"ok125-golden-image-smoke","hostname":"ok125-golden-image-smoke","uuid":"00000000-0000-4000-8000-000000000125"}\n' \
  > "$config_drive_data/meta_data.json"
case "$(uname -s)" in
  Darwin)
    command -v hdiutil >/dev/null 2>&1 || {
      echo "ERROR: hdiutil is required to create the KubeVirt ConfigDrive" >&2
      exit 2
    }
    hdiutil makehybrid -quiet -iso -joliet \
      -iso-volume-name config-2 \
      -joliet-volume-name config-2 \
      -o "$config_drive_iso" \
      "$config_drive_root"
    if [ -f "$config_drive_iso.cdr" ] && [ ! -f "$config_drive_iso" ]; then
      mv "$config_drive_iso.cdr" "$config_drive_iso"
    fi
    ;;
  Linux)
    if command -v xorrisofs >/dev/null 2>&1; then
      iso_tool=xorrisofs
    elif command -v genisoimage >/dev/null 2>&1; then
      iso_tool=genisoimage
    else
      echo "ERROR: xorrisofs or genisoimage is required to create the KubeVirt ConfigDrive" >&2
      exit 2
    fi
    "$iso_tool" -quiet -output "$config_drive_iso" -volid config-2 \
      -joliet -rock "$config_drive_root"
    ;;
esac
if [ ! -f "$config_drive_iso" ]; then
  echo "ERROR: ConfigDrive creation did not produce $config_drive_iso" >&2
  exit 1
fi
rm -f "$scratch"
qemu-img create -q -f qcow2 -F qcow2 -b "$image" "$scratch"

case "$(uname -s)" in
  Darwin)
    if [ "$(uname -m)" = "x86_64" ] &&
      qemu-system-x86_64 -accel help 2>&1 | grep -q '^hvf$'; then
      accelerator="hvf"
      cpu="host"
    else
      accelerator="tcg"
      cpu="max"
    fi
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
  -name ok125-golden-image-smoke \
  -machine "q35,accel=$accelerator" \
  -cpu "$cpu" \
  -smp 2 \
  -m 2048 \
  -drive "if=none,id=flatcar,file=$scratch,format=qcow2" \
  -device virtio-blk-pci,drive=flatcar,bootindex=1 \
  -drive "if=none,id=configdrive,file=$config_drive_iso,format=raw,media=cdrom,readonly=on" \
  -device ide-cd,drive=configdrive \
  -object rng-random,filename=/dev/urandom,id=rng0 \
  -device virtio-rng-pci,rng=rng0 \
  -netdev user,id=restrictednet,restrict=on \
  -device virtio-net-pci,netdev=restrictednet \
  -nographic \
  -monitor none \
  > "$serial_log" 2>&1 &
qemu_pid=$!

attempt=0
while [ "$attempt" -lt "$timeout_seconds" ]; do
  if grep -q "OK125_GOLDEN_IMAGE_PASS" "$serial_log"; then
    break
  fi
  if ! kill -0 "$qemu_pid" 2>/dev/null; then
    break
  fi
  attempt=$((attempt + 1))
  sleep 1
done

if ! grep -q "OK125_GOLDEN_IMAGE_PASS" "$serial_log"; then
  printf '{\n  "schema_version": 1,\n  "suite": "OK-125-golden-qemu",\n  "status": "FAIL",\n  "source_commit": "%s",\n  "worktree_clean": %s,\n  "external_network_allowed": false,\n  "ssh_credentials_provisioned": false,\n  "ssh_lifecycle_authority_configured": false\n}\n' \
    "$source_commit" "$source_clean" > "$result"
  echo "FAIL: QEMU guest did not emit OK125_GOLDEN_IMAGE_PASS" >&2
  tail -n 100 "$serial_log" >&2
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
  config_drive_sha256=$(shasum -a 256 "$config_drive_iso" | awk '{print $1}')
else
  ignition_sha256=$(sha256sum "$ignition" | awk '{print $1}')
  config_drive_sha256=$(sha256sum "$config_drive_iso" | awk '{print $1}')
fi
printf '{\n  "schema_version": 1,\n  "suite": "OK-125-golden-qemu",\n  "status": "PASS",\n  "scope": "offline-golden-image-smoke-not-runtime-adoption",\n  "source_commit": "%s",\n  "worktree_clean": %s,\n  "image_sha256": "sha256:%s",\n  "ignition_sha256": "sha256:%s",\n  "config_drive_sha256": "sha256:%s",\n  "config_drive_transport": "cloudInitConfigDrive/openstack/latest",\n  "kubernetes_version": "v1.34.1",\n  "accelerator": "%s",\n  "network_link_configured": true,\n  "external_network_allowed": false,\n  "ssh_credentials_provisioned": false,\n  "ssh_service_masked_by_smoke_fixture": true,\n  "ssh_lifecycle_authority_configured": false,\n  "runtime_gates": {\n    "G1_kubernetes_node_ready": "NOT_TESTED",\n    "G2_day2_node_replacement": "NOT_TESTED",\n    "G3_provider_scoped_bootstrap_secret": "NOT_TESTED",\n    "G4_arm64_boot_update_rollback": "NOT_TESTED",\n    "G5_flatcar_kubevirt_support_decision": "NOT_DECIDED"\n  }\n}\n' \
  "$source_commit" "$source_clean" "$image_sha256" "$ignition_sha256" \
  "$config_drive_sha256" "$accelerator" > "$result"

printf 'PASS golden image boots without external network; Kubernetes v1.34.1 binaries execute\n'
printf 'Evidence: %s\n' "$result"
