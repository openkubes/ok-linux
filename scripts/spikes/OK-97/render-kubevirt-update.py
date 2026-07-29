#!/usr/bin/env python3
"""Render an offline, no-network KubeVirt Flatcar update evidence VM."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import yaml


ROOT = Path(__file__).resolve().parents[3]
SPIKE = ROOT / "docs" / "spikes" / "OK-97"
BUTANE = SPIKE / ".tools" / "butane-v0.28.0"
BUTANE_INPUT = SPIKE / "fixtures" / "update-runtime.bu"
TEMPLATE = SPIKE / "fixtures" / "kubevirt-update-vm.yaml"


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"ERROR: {name} is required")
    return value


def main() -> int:
    mode = required("MODE").lower()
    if mode not in {"healthy", "failure"}:
        raise SystemExit("ERROR: MODE must be healthy or failure")
    namespace = required("NAMESPACE")
    root_pvc = required("ROOT_PVC")
    payload_pvc = required("PAYLOAD_PVC")
    vm_name = f"ok97-flatcar-update-{mode}"
    ignition_secret_name = f"{vm_name}-ignition"
    out = SPIKE / ".evidence" / "kubevirt-update" / mode
    out.mkdir(parents=True, exist_ok=True)

    source = BUTANE_INPUT.read_text(encoding="utf-8")
    replacements = {
        "oem-qemu.gz": "oem-kubevirt.gz",
        "virtio-ok97payload-part1": "virtio-ok97payload",
        "Type=vfat": "Type=iso9660",
    }
    for old, new in replacements.items():
        if source.count(old) != 1:
            raise SystemExit(f"ERROR: expected exactly one provider token: {old}")
        source = source.replace(old, new)
    source_config = yaml.safe_load(source)
    if mode == "failure":
        source_config["storage"]["files"].append(
            {
                "path": "/etc/ok97/force-failure",
                "overwrite": True,
                "mode": 0o644,
                "contents": {"inline": "FAILURE\n"},
            }
        )
    source = yaml.safe_dump(source_config, sort_keys=False)

    rendered = subprocess.run(
        [str(BUTANE), "--strict", "--pretty"],
        input=source.encode(),
        check=True,
        capture_output=True,
    ).stdout
    ignition = json.loads(rendered)
    serialized = json.dumps(ignition, sort_keys=True)
    if any(field in serialized for field in ("sshAuthorizedKeys", "passwordHash")):
        raise SystemExit("ERROR: rendered Ignition contains an access credential")

    manifest = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    manifest["metadata"]["name"] = vm_name
    manifest["metadata"]["namespace"] = namespace
    template = manifest["spec"]["template"]
    template["metadata"]["labels"]["kubevirt.io/domain"] = vm_name
    pod_spec = template["spec"]
    volumes = {item["name"]: item for item in pod_spec["volumes"]}
    volumes["rootdisk"]["persistentVolumeClaim"]["claimName"] = root_pvc
    volumes["payload"]["persistentVolumeClaim"]["claimName"] = payload_pvc
    volumes["ignition"]["cloudInitConfigDrive"]["secretRef"]["name"] = (
        ignition_secret_name
    )
    devices = pod_spec["domain"]["devices"]
    if devices.get("autoattachPodInterface") is not False:
        raise SystemExit("ERROR: KubeVirt update VM must not attach a pod network")
    payload_disk = next(item for item in devices["disks"] if item["name"] == "payload")
    if payload_disk["disk"].get("readonly") is not True:
        raise SystemExit("ERROR: update payload must be read-only")

    manifest_path = out / "virtualmachine.yaml"
    ignition_path = out / "ignition.json"
    result_path = out / "render-result.json"
    ignition_path.write_bytes(rendered)
    # KubeVirt v1.8.1 requires the key name "userdata" for this
    # cloudInitConfigDrive.secretRef path. The value is credential-free,
    # versioned Ignition; Secret is transport here, not a secret-value claim.
    secret = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": ignition_secret_name,
            "namespace": namespace,
            "labels": {
                "app.kubernetes.io/name": "ok97-flatcar-update-spike",
                "ok-linux.openkubes.io/ticket": "OK-97",
            },
        },
        "type": "Opaque",
        "stringData": {
            "userdata": json.dumps(ignition, sort_keys=True, separators=(",", ":"))
        },
    }
    manifest_path.write_text(
        yaml.safe_dump_all([secret, manifest], sort_keys=False),
        encoding="utf-8",
    )
    result_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "suite": "OK-97-render-kubevirt-update",
                "status": "PASS",
                "mode": mode,
                "namespace": namespace,
                "root_pvc": root_pvc,
                "payload_pvc": payload_pvc,
                "pod_network_attached": False,
                "payload_read_only": True,
                "ignition_transport": "cloudInitConfigDrive.secretRef",
                "ignition_contains_secret_values": False,
                "oem_extension": "kubevirt",
                "ignition_sha256": hashlib.sha256(rendered).hexdigest(),
                "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
