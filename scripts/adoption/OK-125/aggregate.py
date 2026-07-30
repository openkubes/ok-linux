#!/usr/bin/env python3
"""Aggregate curated OK-125 evidence without promoting the candidate."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
CANDIDATE_PATH = ADOPTION / "flatcar-kubevirt-candidate.yaml"
PRODUCTION_PROFILE_PATH = ROOT / "profiles" / "flatcar-kubevirt" / "profile.yaml"
STATIC_RESULT_PATH = ADOPTION / ".evidence" / "static.json"
EXPECTED_GATES = {
    "G1_kubernetes_node_ready": "PASS",
    "G2_day2_node_replacement": "PASS",
    "G3_provider_scoped_bootstrap_secret": "PASS",
    "G4_arm64_boot_update_rollback": "NOT_APPLICABLE",
    "G5_flatcar_kubevirt_support_decision": "CONSTRAINED_ACCEPTED",
}
CHECKS: list[dict[str, str]] = []


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def check(condition: bool, message: str) -> None:
    status = "PASS" if condition else "FAIL"
    CHECKS.append({"check": message, "status": status})
    print(f"{status} {message}", file=sys.stdout if condition else sys.stderr)


def overall_status() -> str:
    return (
        "PASS"
        if CHECKS and all(item["status"] == "PASS" for item in CHECKS)
        else "FAIL"
    )


def main() -> int:
    candidate = load_yaml(CANDIDATE_PATH)
    production_profile = load_yaml(PRODUCTION_PROFILE_PATH)
    static_result = json.loads(STATIC_RESULT_PATH.read_text(encoding="utf-8"))
    support = candidate["support_decision"]
    gates = candidate["runtime_gates"]

    acceptance_record = ROOT / candidate["runtime_evidence"]["acceptance_record"]
    decision_record = ROOT / support["decision_ref"]

    check(
        static_result["status"] == "PASS"
        and static_result["identity"] == candidate["identity"]["digest"],
        "current candidate passes its owning static validator",
    )
    check(
        gates == EXPECTED_GATES,
        "G1-G3 runtime results and G4-G5 decisions match the accepted envelope",
    )
    check(
        acceptance_record.is_file() and decision_record.is_file(),
        "curated runtime and architecture decision records are present",
    )
    check(
        support["outcome"] == "constrained"
        and support["envelope"]["architectures"] == ["amd64"]
        and "arm64" in support["exclusions"],
        "constrained support is fail-closed to amd64",
    )
    check(
        candidate["metadata"]["status"] == "constrained-approved"
        and candidate["metadata"]["deployable"] is False
        and candidate["promotion"]["status"] == "ENABLED_CONSTRAINED"
        and production_profile["metadata"]["status"]
        == "production-constrained"
        and production_profile["metadata"]["deployable"] is True
        and support["ordinary_lifecycle_enabled"] is True,
        "historical candidate stays closed while the exact profile is promoted",
    )
    check(
        candidate["lifecycle"]["ssh_lifecycle_authority"] is False
        and candidate["lifecycle"]["imperative_guest_mutation_allowed"] is False
        and support["lifecycle"]["in_place_update_authority"] is False,
        "supported lifecycle remains replacement-only without guest mutation",
    )

    status = overall_status()
    result_path = Path(
        os.environ.get(
            "OK125_AGGREGATE_RESULT",
            ADOPTION / ".evidence" / "aggregate.json",
        )
    )
    payload = {
        "schema_version": 1,
        "suite": "OK-125-evidence",
        "status": status,
        "decision_status": gates[
            "G5_flatcar_kubevirt_support_decision"
        ],
        "deployment_status": "ENABLED_CONSTRAINED",
        "production_profile": str(PRODUCTION_PROFILE_PATH.relative_to(ROOT)),
        "support_envelope": {
            "architecture": "amd64",
            "provider": support["envelope"]["provider"],
            "flatcar_version": support["envelope"]["flatcar_version"],
            "kubernetes_versions": support["envelope"][
                "kubernetes_versions"
            ],
        },
        "gates": gates,
        "checks": CHECKS,
    }
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(f"OVERALL {status}")
    print("DECISION CONSTRAINED_ACCEPTED")
    print("DEPLOYMENT ENABLED_CONSTRAINED")
    print(f"Evidence: {result_path.relative_to(ROOT)}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, TypeError, ValueError, OSError, yaml.YAMLError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        raise SystemExit(1)
