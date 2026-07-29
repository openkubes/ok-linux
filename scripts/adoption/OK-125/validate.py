#!/usr/bin/env python3
"""Offline fail-closed validation for the OK-125 Flatcar candidate profile."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
CANDIDATE_PATH = ADOPTION / "flatcar-kubevirt-candidate.yaml"
PLAN_PATH = ADOPTION / "evidence-plan.md"
TALOS_BASELINE_PATH = ROOT / "docs" / "spikes" / "OK-97" / "talos-baseline.sha256"
RESULTS: list[dict[str, str]] = []
EXPECTED_BOOT_DIGEST = (
    "sha256:6ed6c46d843c8d2a56b2213edf6888e8a65984a92bd06f15e2cec0880a834704"
)
EXPECTED_CAPK_TEMPLATE_DIGEST = (
    "sha256:cc11e9caa0e9ba6284f7f1b47b612d8c52a5bb9a14e66a642a1bfa4719ebae13"
)
EXPECTED_IDENTITY_INPUTS = [
    "contract_ref",
    "distribution",
    "channel",
    "version",
    "architecture",
    "provider",
    "boot_image_digest",
    "bootstrap_format",
    "kubernetes_version",
]


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def check(condition: bool, message: str) -> None:
    status = "PASS" if condition else "FAIL"
    RESULTS.append({"check": message, "status": status})
    print(f"{status} {message}", file=sys.stdout if condition else sys.stderr)


def canonical_digest(value) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def identity_input(candidate: dict) -> dict:
    implementation = candidate["implementation"]
    artifacts = candidate["artifacts"]
    return {
        "contract_ref": candidate["contract_ref"],
        "distribution": implementation["distribution"],
        "channel": implementation["channel"],
        "version": str(implementation["version"]),
        "architecture": implementation["architecture"],
        "provider": implementation["provider"],
        "boot_image_digest": artifacts["boot_image"]["digest"],
        "bootstrap_format": candidate["bootstrap"]["format"],
        "kubernetes_version": artifacts["kubernetes_payload"]["version"],
    }


def validate_talos_baseline() -> None:
    for line in TALOS_BASELINE_PATH.read_text(encoding="utf-8").splitlines():
        expected, relative = line.split(maxsplit=1)
        path = ROOT / relative
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        check(actual == expected, f"Talos input unchanged: {relative}")


def result_status() -> str:
    return (
        "PASS"
        if RESULTS and all(result["status"] == "PASS" for result in RESULTS)
        else "FAIL"
    )


def write_result(identity: str | None = None, error: str | None = None) -> None:
    result_path = Path(
        os.environ.get(
            "OK125_RESULT",
            ADOPTION / ".evidence" / "static.json",
        )
    )
    payload: dict[str, object] = {
        "schema_version": 1,
        "suite": "OK-125-static",
        "status": result_status(),
        "scope": "candidate-profile-readiness-not-runtime-adoption",
        "checks": RESULTS,
    }
    if identity:
        payload["identity"] = identity
    if error:
        payload["error"] = error
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    candidate = load_yaml(CANDIDATE_PATH)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    candidate_text = CANDIDATE_PATH.read_text(encoding="utf-8")

    check(
        candidate["contract_ref"] == "ADR-Platform-016",
        "candidate references the unchanged ADR-016 contract",
    )
    check(
        candidate["metadata"]["status"] == "adoption-gated"
        and candidate["metadata"]["deployable"] is False,
        "candidate is explicitly non-deployable",
    )
    check(
        candidate["implementation"]
        == {
            "distribution": "flatcar",
            "channel": "stable",
            "version": "4593.2.4",
            "architecture": "amd64",
            "provider": "kubevirt",
        },
        "Flatcar/KubeVirt profile semantics are explicit and pinned",
    )

    boot = candidate["artifacts"]["boot_image"]
    check(
        boot["file"] == "flatcar_production_kubevirt_image.qcow2"
        and boot["digest"] == EXPECTED_BOOT_DIGEST
        and (ROOT / boot["signature_evidence"]).is_file(),
        "KubeVirt boot artifact has a pinned verified digest",
    )
    distribution = boot["runtime_distribution"]
    check(
        distribution["type"] == "platform-owned-pvc"
        and distribution["published"] is False
        and distribution["namespace"]
        and distribution["claim"],
        "golden image is platform-scoped and still unpublished",
    )
    check(
        candidate["artifacts"]["kubernetes_payload"]["delivery"]
        == "platform-owned-golden-image"
        and candidate["artifacts"]["kubernetes_payload"]["published"] is False,
        "Kubernetes payload remains an explicit publication blocker",
    )

    bootstrap = candidate["bootstrap"]
    check(
        bootstrap["format"] == "ignition"
        and bootstrap["dynamic_data_authority"] == "cabpk-runtime-secret"
        and bootstrap["provider_transport"]
        == "capk-config-drive-secret-reference",
        "bootstrap authority and provider transport are separated",
    )
    check(
        bootstrap["virtual_machine_bootstrap_check"] == "none"
        and bootstrap["authorized_keys_allowed"] is False
        and candidate["lifecycle"]["ssh_lifecycle_authority"] is False,
        "SSH is absent from the supported lifecycle",
    )
    check(
        candidate["lifecycle"]["day2_os_change"]
        == "node-replacement-from-versioned-input"
        and candidate["lifecycle"]["imperative_guest_mutation_allowed"] is False,
        "Day-2 OS convergence remains declarative replacement",
    )

    gates = candidate["runtime_gates"]
    expected_gates = {
        "G1_kubernetes_node_ready": "NOT_TESTED",
        "G2_day2_node_replacement": "NOT_TESTED",
        "G3_provider_scoped_bootstrap_secret": "NOT_TESTED",
        "G4_arm64_boot_update_rollback": "NOT_TESTED",
        "G5_flatcar_kubevirt_support_decision": "NOT_DECIDED",
    }
    check(
        gates == expected_gates,
        "no runtime or support gate is claimed from static evidence",
    )
    check(
        candidate["upstream_basis"]["capk_version"] == "v0.11.2"
        and candidate["upstream_basis"]["flatcar_template_digest"]
        == EXPECTED_CAPK_TEMPLATE_DIGEST,
        "upstream CAPK comparison is versioned and digest-bound",
    )

    secret_patterns = (
        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
        r"(?im)^\s*(?:password|token|client[_-]?secret)\s*:\s*\S+",
        r"(?im)^\s*sshAuthorizedKeys\s*:",
    )
    check(
        not any(re.search(pattern, candidate_text) for pattern in secret_patterns),
        "candidate contains no secret or authorized-key value",
    )

    expected_plan_terms = (
        "make ok125-static",
        "make ok125-render",
        "KubeadmBootstrapFormatIgnition",
        "virtualMachineBootstrapCheck.checkStrategy: none",
        "Until the final decision is recorded, Flatcar remains **not approved",
    )
    check(
        all(term in plan for term in expected_plan_terms),
        "executable evidence plan retains its fail-closed guardrails",
    )

    computed_identity = canonical_digest(identity_input(candidate))
    check(
        candidate["identity"]["algorithm"] == "sha256"
        and candidate["identity"]["inputs"] == EXPECTED_IDENTITY_INPUTS
        and candidate["identity"]["digest"] == computed_identity,
        "declared candidate identity matches canonical non-secret inputs",
    )
    changed = identity_input(candidate)
    changed["version"] = "4593.2.5"
    check(
        canonical_digest(changed) != computed_identity,
        "a version change produces a replacement identity",
    )

    validate_talos_baseline()
    print(f"IDENTITY {computed_identity}")
    write_result(identity=computed_identity)
    return 0 if result_status() == "PASS" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, TypeError, ValueError, OSError, yaml.YAMLError) as error:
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
