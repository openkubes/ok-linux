#!/usr/bin/env python3
"""Offline contract/profile checks for the OK-97 Flatcar spike."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
SPIKE = ROOT / "docs" / "spikes" / "OK-97"
FIXTURES = SPIKE / "fixtures"
RESULTS = []


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def canonical_digest(value) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def check(condition: bool, message: str) -> None:
    status = "PASS" if condition else "FAIL"
    RESULTS.append({"check": message, "status": status})
    print(f"{status} {message}", file=sys.stdout if condition else sys.stderr)


def result_status() -> str:
    return (
        "PASS"
        if RESULTS and all(result["status"] == "PASS" for result in RESULTS)
        else "FAIL"
    )


def write_result(identity=None, error=None) -> None:
    result_path = os.environ.get("OK97_RESULT")
    if not result_path:
        return
    payload = {
        "schema_version": 1,
        "suite": "OK-97-static",
        "status": result_status(),
        "checks": RESULTS,
    }
    if identity is not None:
        payload["identity"] = identity
    if error is not None:
        payload["error"] = error
    path = Path(result_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    contract = load_yaml(SPIKE / "contract.yaml")
    profile = load_yaml(SPIKE / "flatcar-profile.yaml")
    core = load_yaml(FIXTURES / "core.bu")
    overlays = [
        load_yaml(FIXTURES / "providers" / "kubevirt.yaml"),
        load_yaml(FIXTURES / "providers" / "qemu-arm64.yaml"),
    ]

    guarantees = {item["id"]: item for item in contract["guarantees"]}
    expected = {
        "declarative-lifecycle",
        "image-identity",
        "transactional-upgrade",
        "sovereign-distribution",
        "amd64",
        "arm64",
        "unattended-ab-rollback",
    }
    check(set(guarantees) == expected, "ADR-016 guarantees are complete")
    lifecycle = guarantees["declarative-lifecycle"]
    check(lifecycle["ssh_required"] is False, "shared lifecycle does not require SSH")
    check(
        lifecycle["imperative_node_mutation"] is False,
        "shared lifecycle forbids imperative mutation",
    )
    check(
        profile["contract_ref"] == "ADR-Platform-016",
        "Flatcar profile binds to the unchanged shared contract",
    )
    ssh = profile["ssh_policy"]
    check(ssh["technically_present"] is True, "SSH presence is explicit profile policy")
    check(
        not ssh["supported_lifecycle_dependency"]
        and not ssh["configuration_authority"]
        and not ssh["recovery_authority"],
        "SSH is not a supported Flatcar lifecycle authority",
    )
    check(
        profile["lifecycle"]["day2_os_change"]
        == "node-replacement-from-versioned-input",
        "Flatcar Day-2 OS changes use replacement",
    )

    overlay_keys = {"provider", "architecture", "image", "ignition_transport",
                    "profile_status", "upstream_support"}
    check(
        all(set(overlay) <= overlay_keys for overlay in overlays),
        "provider overlays cannot redefine shared contract semantics",
    )
    check(
        {overlay["architecture"] for overlay in overlays} == {"amd64", "arm64"},
        "provider evidence covers amd64 and arm64",
    )
    kubevirt_overlay = next(
        overlay for overlay in overlays if overlay["provider"] == "kubevirt"
    )
    check(
        kubevirt_overlay["image"]["artifact"]
        == "flatcar_production_kubevirt_image.qcow2",
        "KubeVirt profile selects the Flatcar KubeVirt OEM image",
    )

    fixture_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(FIXTURES.rglob("*"))
        if path.is_file()
    )
    # Evidence-hygiene lint for committed spike fixtures. This intentionally
    # complements review/runtime evidence; it is not a security boundary.
    forbidden_commands = re.compile(
        r"(?mi)^\s*(?:execstart=)?\s*(?:sudo\s+)?"
        r"(?:ssh|scp|sftp|apt(?:-get)?|dnf|yum|apk)\b"
    )
    check(
        forbidden_commands.search(fixture_text) is None,
        "fixtures contain no imperative remote-shell or package-manager path",
    )
    secret_patterns = [
        re.compile(pattern, re.IGNORECASE)
        for pattern in (
            r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
            r"\bpassword\s*[:=]\s*\S+",
            r"\btoken\s*[:=]\s*[A-Za-z0-9._-]{12,}",
            r"\bclient[_-]?secret\s*[:=]\s*\S+",
        )
    ]
    check(
        not any(pattern.search(fixture_text) for pattern in secret_patterns),
        "fixtures contain no inline secret values",
    )

    identity_input = {
        "profile": profile,
        "core": core,
        "overlays": overlays,
        "image_digest": "sha256:" + ("0" * 64),
        "ignition_digest": "sha256:" + ("1" * 64),
    }
    first = canonical_digest(identity_input)
    second = canonical_digest(identity_input)
    check(first == second, "identical declarative input has identical identity")
    changed = dict(identity_input)
    changed["image_digest"] = "sha256:" + ("2" * 64)
    check(
        canonical_digest(changed) != first,
        "image change produces a different identity",
    )

    check(core["variant"] == "flatcar", "Butane fixture selects Flatcar")
    check(core["version"] == "1.0.0", "Butane fixture pins a stable config spec")
    units = {unit["name"]: unit for unit in core["systemd"]["units"]}
    bootstrap = units["ok-kubernetes-bootstrap.service"]["contents"]
    check(
        "kubeadm init --config" in bootstrap and units[
            "ok-kubernetes-bootstrap.service"
        ]["enabled"],
        "Kubernetes bootstrap is declared as an enabled systemd unit",
    )

    print(f"IDENTITY {first}")
    write_result(identity=first)
    return 0 if result_status() == "PASS" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, TypeError, yaml.YAMLError) as error:
        RESULTS.append(
            {
                "check": "validator execution",
                "status": "FAIL",
                "detail": str(error),
            }
        )
        write_result(error=str(error))
        print(f"FAIL {error}", file=sys.stderr)
        raise SystemExit(1)
