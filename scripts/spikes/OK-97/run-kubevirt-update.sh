#!/bin/sh
set -eu

source_version="4593.2.3"
target_version="4593.2.4"
namespace="${OK97_NAMESPACE:-ok97-flatcar-update}"
kubeconfig="${OK97_KUBECONFIG:-}"
storage_class="${OK97_STORAGE_CLASS:-ok-storage-block}"
upload_port="${OK97_UPLOAD_PORT:-18443}"
case_timeout="${OK97_KUBEVIRT_CASE_TIMEOUT_SECONDS:-900}"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
tool_dir="$spike/.tools/flatcar-update-$source_version-to-$target_version-amd64"
out="$spike/.evidence/kubevirt-update"
source_image="$tool_dir/flatcar_production_kubevirt_image-$source_version.qcow2"
payload="$tool_dir/flatcar_production_update-$target_version.gz"
oem_extension="$tool_dir/oem-kubevirt-$target_version.gz"
butane="$spike/.tools/butane-v0.28.0"
port_forward_pid=""
console_pid=""
namespace_created=false

if [ -z "$kubeconfig" ]; then
  echo "ERROR: OK97_KUBECONFIG must name the intended KubeVirt cluster" >&2
  exit 2
fi
export KUBECONFIG="$kubeconfig"

cleanup() {
  if [ -n "$console_pid" ] && kill -0 "$console_pid" 2>/dev/null; then
    kill "$console_pid" 2>/dev/null || true
    wait "$console_pid" 2>/dev/null || true
  fi
  if [ -n "$port_forward_pid" ] && kill -0 "$port_forward_pid" 2>/dev/null; then
    kill "$port_forward_pid" 2>/dev/null || true
    wait "$port_forward_pid" 2>/dev/null || true
  fi
  if [ "$namespace_created" = true ]; then
    pvs=$(
      kubectl --kubeconfig "$kubeconfig" get pv \
        -o custom-columns='NAME:.metadata.name,NS:.spec.claimRef.namespace' \
        --no-headers 2>/dev/null |
        awk -v ns="$namespace" '$2 == ns { print $1 }'
    )
    for pv in $pvs; do
      kubectl --kubeconfig "$kubeconfig" patch pv "$pv" --type merge \
        -p '{"spec":{"persistentVolumeReclaimPolicy":"Delete"}}' >/dev/null
    done
    kubectl --kubeconfig "$kubeconfig" delete namespace "$namespace" \
      --wait=true --timeout=240s >/dev/null || true
  fi
}
trap cleanup EXIT HUP INT TERM

for command_name in kubectl virtctl hdiutil python3; do
  command -v "$command_name" >/dev/null 2>&1 || {
    echo "ERROR: $command_name is required" >&2
    exit 2
  }
done
for required_file in "$source_image" "$payload" "$oem_extension" "$butane"; do
  if [ ! -f "$required_file" ]; then
    echo "ERROR: missing $required_file; run make ok97-update-tools" >&2
    exit 2
  fi
done
if kubectl --kubeconfig "$kubeconfig" get namespace "$namespace" >/dev/null 2>&1; then
  echo "ERROR: namespace already exists: $namespace" >&2
  exit 2
fi

media="$out/media"
mkdir -p "$media"
rm -f "$media/flatcar_production_update.gz" \
  "$media/oem-kubevirt.gz" "$out/payload.iso"
ln "$payload" "$media/flatcar_production_update.gz" 2>/dev/null ||
  cp "$payload" "$media/flatcar_production_update.gz"
ln "$oem_extension" "$media/oem-kubevirt.gz" 2>/dev/null ||
  cp "$oem_extension" "$media/oem-kubevirt.gz"
hdiutil makehybrid -quiet -iso -joliet -o "$out/payload.iso" "$media"

kubectl --kubeconfig "$kubeconfig" create namespace "$namespace" >/dev/null
namespace_created=true
kubectl --kubeconfig "$kubeconfig" label namespace "$namespace" \
  ok-linux.openkubes.io/ticket=OK-97 >/dev/null

for mode in healthy failure; do
  upper_mode=$(printf '%s' "$mode" | tr '[:lower:]' '[:upper:]')
  MODE="$upper_mode" \
    NAMESPACE="$namespace" \
    ROOT_PVC="ok97-root-$mode" \
    PAYLOAD_PVC="ok97-payload" \
    python3 "$root/scripts/spikes/OK-97/render-kubevirt-update.py" >/dev/null
  kubectl --kubeconfig "$kubeconfig" apply \
    --server-side --dry-run=server \
    -f "$out/$mode/virtualmachine.yaml" >/dev/null
done

kubectl --kubeconfig "$kubeconfig" -n cdi port-forward \
  service/cdi-uploadproxy "$upload_port:443" >"$out/upload-proxy.log" 2>&1 &
port_forward_pid=$!
upload_wait=0
while [ "$upload_wait" -lt 30 ]; do
  if grep -q "Forwarding from" "$out/upload-proxy.log"; then
    break
  fi
  if ! kill -0 "$port_forward_pid" 2>/dev/null; then
    echo "ERROR: CDI upload-proxy port-forward failed" >&2
    sed -n '1,120p' "$out/upload-proxy.log" >&2
    exit 1
  fi
  upload_wait=$((upload_wait + 1))
  sleep 1
done

upload() {
  name=$1
  size=$2
  image=$3
  printf 'UPLOAD %s (%s)\n' "$name" "$size"
  virtctl image-upload pvc "$name" \
    --namespace "$namespace" \
    --size "$size" \
    --image-path "$image" \
    --storage-class "$storage_class" \
    --access-mode ReadWriteOnce \
    --volume-mode filesystem \
    --force-bind \
    --uploadproxy-url "https://127.0.0.1:$upload_port" \
    --insecure \
    --wait-secs 300
}

upload ok97-root-healthy 15Gi "$source_image"
upload ok97-root-failure 15Gi "$source_image"
upload ok97-payload 1Gi "$out/payload.iso"

for mode in healthy failure; do
  kubectl --kubeconfig "$kubeconfig" apply \
    -f "$out/$mode/virtualmachine.yaml" >/dev/null
done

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
  vm="ok97-flatcar-update-$mode"
  serial="$out/$mode/serial.log"
  : > "$serial"
  virtctl start "$vm" --namespace "$namespace" --paused >/dev/null
  kubectl --kubeconfig "$kubeconfig" -n "$namespace" wait \
    --for=jsonpath='{.status.phase}'=Running "vmi/$vm" --timeout=300s >/dev/null
  pod=$(
    kubectl --kubeconfig "$kubeconfig" -n "$namespace" get pod \
      -l "kubevirt.io/domain=$vm" \
      -o jsonpath='{.items[0].metadata.name}'
  )
  vmi_uid=$(
    kubectl --kubeconfig "$kubeconfig" -n "$namespace" get "vmi/$vm" \
      -o jsonpath='{.metadata.uid}'
  )
  serial_source="/var/run/kubevirt-private/$vmi_uid/virt-serial0-log"
  console_wait=0
  while [ "$console_wait" -lt 60 ]; do
    if kubectl --kubeconfig "$kubeconfig" -n "$namespace" exec "$pod" \
      -c compute -- test -f "$serial_source" 2>/dev/null; then
      break
    fi
    console_wait=$((console_wait + 1))
    sleep 1
  done
  if ! kubectl --kubeconfig "$kubeconfig" -n "$namespace" exec "$pod" \
    -c compute -- test -f "$serial_source" 2>/dev/null; then
    echo "ERROR: serial log did not appear for paused VM $vm" >&2
    return 1
  fi
  kubectl --kubeconfig "$kubeconfig" -n "$namespace" exec "$pod" \
    -c compute -- tail -n +1 -F "$serial_source" >"$serial" 2>&1 &
  console_pid=$!
  sleep 1
  if ! kill -0 "$console_pid" 2>/dev/null; then
    echo "ERROR: serial log stream exited before unpausing $vm" >&2
    sed -n '1,120p' "$serial" >&2
    return 1
  fi
  virtctl unpause vm "$vm" --namespace "$namespace" >/dev/null
  printf 'RUN %s: timeout=%ss, serial=%s\n' "$mode" "$case_timeout" "$serial"

  elapsed=0
  while [ "$elapsed" -lt "$case_timeout" ]; do
    if grep -q "$final_marker" "$serial"; then
      break
    fi
    elapsed=$((elapsed + 15))
    sleep 15
    phase=$(
      kubectl --kubeconfig "$kubeconfig" -n "$namespace" get vmi "$vm" \
        -o jsonpath='{.status.phase}' 2>/dev/null || true
    )
    progress=$(grep -a 'OK97_' "$serial" | tail -n 1 | tr -d '\r' || true)
    printf 'WAIT %s %ss: phase=%s marker=%s\n' \
      "$mode" "$elapsed" "${phase:-Pending}" "${progress:-guest-booting}"
  done
  if ! grep -q "$final_marker" "$serial"; then
    echo "ERROR: $mode did not emit $final_marker" >&2
    tail -n 120 "$serial" >&2
    return 1
  fi

  kubectl --kubeconfig "$kubeconfig" -n "$namespace" wait \
    --for=jsonpath='{.status.phase}'=Succeeded "vmi/$vm" --timeout=180s >/dev/null
  if kill -0 "$console_pid" 2>/dev/null; then
    kill "$console_pid" 2>/dev/null || true
  fi
  wait "$console_pid" 2>/dev/null || true
  console_pid=""

  grep -q "source_version=$source_version" "$serial"
  grep -q "source_active=/dev/vda3" "$serial"
  grep -q "CURRENT_OP=UPDATE_STATUS_UPDATED_NEED_REBOOT" "$serial"
  if [ "$mode" = healthy ]; then
    require_ordered_markers "$serial" \
      OK97_UPDATE_SOURCE_BEGIN \
      OK97_UPDATE_STAGED \
      OK97_UPDATE_HEALTHY_TARGET_PENDING \
      OK97_UPDATE_HEALTHY_TARGET \
      OK97_UPDATE_HEALTHY_PASS
    grep -q "target_version=$target_version" "$serial"
    grep -q "target_active=/dev/vda4" "$serial"
    grep -q "target_usr_b=.*successful=1" "$serial"
  else
    require_ordered_markers "$serial" \
      OK97_UPDATE_SOURCE_BEGIN \
      OK97_UPDATE_STAGED \
      OK97_UPDATE_FAILURE_TARGET \
      OK97_UPDATE_ROLLBACK_SOURCE \
      OK97_UPDATE_ROLLBACK_PASS
    grep -q "failure_target_version=$target_version" "$serial"
    grep -q "failure_target_active=/dev/vda4" "$serial"
    grep -q "failure_target_usr_b=.*successful=0" "$serial"
    grep -q "rollback_version=$source_version" "$serial"
    grep -q "rollback_active=/dev/vda3" "$serial"
  fi
}

run_case healthy OK97_UPDATE_HEALTHY_PASS
run_case failure OK97_UPDATE_ROLLBACK_PASS

source_sha256=$(cat "$tool_dir/kubevirt-source-image.sha256")
payload_sha256=$(cat "$tool_dir/update-payload.sha256")
oem_sha256=$(cat "$tool_dir/oem-kubevirt.sha256")
printf '%s\n' \
  '{' \
  '  "schema_version": 1,' \
  '  "suite": "OK-97-kubevirt-update-rollback",' \
  '  "status": "PASS",' \
  "  \"source_version\": \"$source_version\"," \
  "  \"target_version\": \"$target_version\"," \
  "  \"source_image_sha256\": \"$source_sha256\"," \
  "  \"update_payload_sha256\": \"$payload_sha256\"," \
  '  "oem_extension": "kubevirt",' \
  "  \"oem_extension_sha256\": \"$oem_sha256\"," \
  '  "pod_network_attached": false,' \
  '  "ssh_transport_configured": false,' \
  '  "healthy_marker": "OK97_UPDATE_HEALTHY_PASS",' \
  '  "rollback_marker": "OK97_UPDATE_ROLLBACK_PASS"' \
  '}' >"$out/result.json"
printf 'PASS KubeVirt Flatcar %s -> %s update and rollback\n' \
  "$source_version" "$target_version"
printf 'Evidence: %s\n' "$out/result.json"
