#!/usr/bin/env python3
"""Render the no-SSH OK-97 KubeVirt evidence manifest."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
SPIKE = ROOT / "docs" / "spikes" / "OK-97"
OUT = SPIKE / ".evidence" / "kubevirt"
BUTANE = SPIKE / ".tools" / "butane-v0.28.0"
BUTANE_INPUT = SPIKE / "fixtures" / "runtime-smoke.bu"
TEMPLATE = SPIKE / "fixtures" / "kubevirt-vm.yaml"


def main() -> int:
    pvc_name = os.environ.get("PVC_NAME", "").strip()
    namespace = os.environ.get("NAMESPACE", "default").strip()
    if not pvc_name:
        raise SystemExit("ERROR: PVC_NAME must name a platform-owned Flatcar golden-image PVC")
    if not BUTANE.is_file():
        raise SystemExit("ERROR: run 'make ok97-tools' first")

    OUT.mkdir(parents=True, exist_ok=True)
    ignition_path = OUT / "ignition.json"
    manifest_path = OUT / "virtualmachine.yaml"
    result_path = OUT / "result.json"

    import subprocess

    rendered = subprocess.run(
        [str(BUTANE), "--strict", "--pretty"],
        input=BUTANE_INPUT.read_bytes(),
        check=True,
        capture_output=True,
    ).stdout
    ignition_path.write_bytes(rendered)
    ignition = json.loads(rendered)

    forbidden = ("sshAuthorizedKeys", "passwordHash")
    serialized_ignition = json.dumps(ignition, sort_keys=True)
    if any(field in serialized_ignition for field in forbidden):
        raise SystemExit("ERROR: rendered Ignition contains an interactive access credential")

    manifest = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    manifest["metadata"]["namespace"] = namespace
    pod_spec = manifest["spec"]["template"]["spec"]
    volumes = {volume["name"]: volume for volume in pod_spec["volumes"]}
    volumes["rootdisk"]["persistentVolumeClaim"]["claimName"] = pvc_name
    # This credential-free static render keeps Ignition inline so the manifest
    # is self-contained. Runtime update evidence separately exercises the
    # installed KubeVirt controller's ConfigDrive Secret reference path.
    volumes["ignition"]["cloudInitConfigDrive"]["userData"] = json.dumps(
        ignition, sort_keys=True, separators=(",", ":")
    )

    devices = pod_spec["domain"]["devices"]
    if devices.get("autoattachPodInterface") is not False:
        raise SystemExit("ERROR: KubeVirt spike VM must not attach a pod interface")
    if "dataVolumeTemplates" in manifest["spec"]:
        raise SystemExit("ERROR: spike VM must consume a platform-owned PVC")

    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=False),
        encoding="utf-8",
    )
    manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    ignition_digest = hashlib.sha256(rendered).hexdigest()
    result_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "suite": "OK-97-render-kubevirt",
                "status": "PASS",
                "namespace": namespace,
                "pvc_name": pvc_name,
                "pod_network_attached": False,
                "ssh_credentials_present": False,
                "ignition_transport": "cloudInitConfigDrive.userData",
                "ignition_sha256": ignition_digest,
                "manifest_sha256": manifest_digest,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"PASS KubeVirt manifest sha256:{manifest_digest}")
    print(f"Evidence: {result_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
