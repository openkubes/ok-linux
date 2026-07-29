#!/usr/bin/env python3
"""Fail closed before OK-125 is allowed to publish a KubeVirt golden image."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
BOUNDARY_PATH = ADOPTION / "publication-boundary.yaml"
CANDIDATE_PATH = ADOPTION / "flatcar-kubevirt-candidate.yaml"
EVIDENCE_PATH = ADOPTION / ".evidence" / "artifacts-amd64.json"
RESULT_PATH = ADOPTION / ".evidence" / "publication-preflight.json"


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def valid_kubeconfig(path: Path | None) -> bool:
    if path is None or not path.is_file():
        return False
    try:
        config = load_yaml(path)
    except (OSError, yaml.YAMLError):
        return False
    return (
        isinstance(config, dict)
        and config.get("apiVersion") == "v1"
        and config.get("kind") == "Config"
        and bool(config.get("current-context"))
        and isinstance(config.get("clusters"), list)
        and isinstance(config.get("contexts"), list)
        and isinstance(config.get("users"), list)
    )


def git_state() -> tuple[str, bool]:
    commit_result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    status_result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return commit_result.stdout.strip(), not status_result.stdout.strip()


def main() -> int:
    started_at = now()
    boundary = load_yaml(BOUNDARY_PATH)
    candidate = load_yaml(CANDIDATE_PATH)
    blockers: list[str] = []
    checks: list[dict[str, str]] = []
    source_commit, source_clean = git_state()

    kubeconfig_value = os.environ.get("OK125_KUBECONFIG", "")
    kubeconfig = Path(kubeconfig_value).expanduser() if kubeconfig_value else None
    kubeconfig_explicit = valid_kubeconfig(kubeconfig)
    checks.append(
        {
            "check": "explicit OK125_KUBECONFIG is structurally valid",
            "status": "PASS" if kubeconfig_explicit else "FAIL",
        }
    )
    if not kubeconfig_explicit:
        blockers.append("OK125_KUBECONFIG must name an explicit valid kubeconfig")

    target = candidate["artifacts"]["boot_image"]["runtime_distribution"]
    declared_target_matches = (
        target["type"] == "platform-owned-pvc"
        and target["namespace"] == boundary["target"]["namespace"]
        and target["claim"] == boundary["target"]["persistent_volume_claim"]
    )
    checks.append(
        {
            "check": "candidate and publication target are identical",
            "status": "PASS" if declared_target_matches else "FAIL",
        }
    )
    if not declared_target_matches:
        blockers.append("candidate publication target differs from the boundary")

    artifact_evidence: dict = {}
    if EVIDENCE_PATH.is_file():
        artifact_evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    evidence_ready = (
        artifact_evidence.get("status")
        == boundary["source"]["required_artifact_evidence_status"]
        and artifact_evidence.get("architecture")
        == boundary["source"]["architecture"]
        and artifact_evidence.get("worktree_clean") is True
        and artifact_evidence.get("source_commit") == source_commit
        and source_clean
    )
    checks.append(
        {
            "check": "amd64 artifact evidence is PASS and source-clean",
            "status": "PASS" if evidence_ready else "FAIL",
        }
    )
    if not evidence_ready:
        blockers.append("clean PASS artifact evidence for amd64 is missing")

    kubernetes_payload = candidate["artifacts"]["kubernetes_payload"]
    golden_image_ready = (
        kubernetes_payload["delivery"]
        == boundary["source"]["required_payload_delivery"]
        and kubernetes_payload["published"] is False
        and "golden_image_digest" in kubernetes_payload
    )
    checks.append(
        {
            "check": "digest-pinned golden image contains the Kubernetes payload",
            "status": "PASS" if golden_image_ready else "FAIL",
        }
    )
    if not golden_image_ready:
        blockers.append(boundary["source"]["blocker"])

    mutation_implemented = (
        boundary["guards"]["cluster_mutation_implemented"] is True
    )
    checks.append(
        {
            "check": "reviewed create-only publication implementation exists",
            "status": "PASS" if mutation_implemented else "FAIL",
        }
    )
    if not mutation_implemented:
        blockers.append("cluster mutation is deliberately not implemented")

    result = {
        "schema_version": 1,
        "suite": "OK-125-publication-preflight",
        "status": "BLOCKED" if blockers else "PASS",
        "scope": "kubevirt-golden-image-publication-boundary",
        "started_at": started_at,
        "completed_at": now(),
        "target": {
            "provider": boundary["target"]["provider"],
            "namespace": boundary["target"]["namespace"],
            "persistent_volume_claim": boundary["target"][
                "persistent_volume_claim"
            ],
        },
        "source_commit": source_commit,
        "worktree_clean": source_clean,
        "checks": checks,
        "blockers": blockers,
        "mutation_attempted": False,
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    if blockers:
        print("BLOCKED KubeVirt publication boundary:")
        for blocker in blockers:
            print(f"- {blocker}")
        print("No cluster mutation was attempted.")
        return 3

    print("PASS KubeVirt publication preflight")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        KeyError,
        OSError,
        TypeError,
        ValueError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as error:
        print(f"FAIL {error}", file=sys.stderr)
        raise SystemExit(1)
