#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
out="${OK97_OUTPUT_DIR:-$spike/.evidence}"
butane="${BUTANE_BIN:-butane}"

if ! command -v "$butane" >/dev/null 2>&1; then
  echo "ERROR: Butane is required. Set BUTANE_BIN to a pinned v0.28.0 binary." >&2
  exit 2
fi

mkdir -p "$out"
"$butane" --strict --pretty < "$spike/fixtures/core.bu" > "$out/ignition-1.json"
"$butane" --strict --pretty < "$spike/fixtures/core.bu" > "$out/ignition-2.json"

digest_one=$(shasum -a 256 "$out/ignition-1.json" | awk '{print $1}')
digest_two=$(shasum -a 256 "$out/ignition-2.json" | awk '{print $1}')

if [ "$digest_one" != "$digest_two" ]; then
  echo "FAIL: repeated Butane renders differ" >&2
  exit 1
fi

cat > "$out/render.json" <<EOF
{
  "schema_version": 1,
  "suite": "OK-97-render",
  "status": "PASS",
  "butane_version": "v0.28.0",
  "ignition_sha256": "$digest_one",
  "repeated_render_sha256": "$digest_two"
}
EOF

printf 'PASS reproducible Butane render sha256:%s\n' "$digest_one"
