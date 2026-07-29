#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
spike="$root/docs/spikes/OK-97"
out="${OK97_OUTPUT_DIR:-$spike/.evidence}"
local_butane="$spike/.tools/butane-v0.28.0"

if [ -n "${BUTANE_BIN:-}" ]; then
  butane="$BUTANE_BIN"
elif [ -x "$local_butane" ]; then
  butane="$local_butane"
else
  butane="butane"
fi

if ! command -v "$butane" >/dev/null 2>&1; then
  echo "ERROR: Butane is required. Run 'make ok97-tools' first." >&2
  exit 2
fi

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    echo "ERROR: shasum or sha256sum is required" >&2
    return 2
  fi
}

mkdir -p "$out"
"$butane" --strict --pretty < "$spike/fixtures/core.bu" > "$out/ignition-1.json"
"$butane" --strict --pretty < "$spike/fixtures/core.bu" > "$out/ignition-2.json"

digest_one=$(sha256_file "$out/ignition-1.json")
digest_two=$(sha256_file "$out/ignition-2.json")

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
