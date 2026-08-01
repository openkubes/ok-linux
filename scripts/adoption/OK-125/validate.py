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
ARTIFACT_MANIFEST_PATH = ADOPTION / "artifact-manifest.yaml"
PUBLICATION_BOUNDARY_PATH = ADOPTION / "publication-boundary.yaml"
PUBLICATION_RECORD_PATH = ADOPTION / "kubevirt-publication-record.md"
RUNTIME_RECORD_PATH = ADOPTION / "runtime-acceptance-record.md"
SUPPORT_DECISION_PATH = (
    ROOT / "docs" / "adr" / "ADR-009-flatcar-kubevirt-constrained-support.md"
)
PRODUCTION_PROFILE_PATH = ROOT / "profiles" / "flatcar-kubevirt" / "profile.yaml"
PROMOTION_RECORD_PATH = ADOPTION / "promotion-record.md"
AGGREGATOR_PATH = ROOT / "scripts" / "adoption" / "OK-125" / "aggregate.py"
PUBLISHER_PATH = ROOT / "scripts" / "adoption" / "OK-125" / "publish_kubevirt.py"
PLAN_PATH = ADOPTION / "evidence-plan.md"
TALOS_BASELINE_PATH = ROOT / "docs" / "spikes" / "OK-97" / "talos-baseline.sha256"
RESULTS: list[dict[str, str]] = []
EXPECTED_BOOT_DIGEST = (
    "sha256:49b72cf26d27d4747d6252c64582f17fdbd7d629993beebbcf997794333a978a"
)
EXPECTED_BASE_BOOT_DIGEST = (
    "sha256:6ed6c46d843c8d2a56b2213edf6888e8a65984a92bd06f15e2cec0880a834704"
)
EXPECTED_GOLDEN_COMPOSITION_DIGEST = (
    "sha256:7138a08b5180807cffbde6b765753bbf8398842bdcb837d2918e5eb2dd9cb513"
)
EXPECTED_CAPK_TEMPLATE_DIGEST = (
    "sha256:cc11e9caa0e9ba6284f7f1b47b612d8c52a5bb9a14e66a642a1bfa4719ebae13"
)
EXPECTED_KUBERNETES_BUNDLE_DIGEST = (
    "sha256:46143b0f7abce264e61ea68e890efa18136a5d29bd98d5a52b97c24851025b31"
)
EXPECTED_ARTIFACT_DIGESTS = {
    "flatcar": {
        "amd64": {
            "boot_image": "6ed6c46d843c8d2a56b2213edf6888e8a65984a92bd06f15e2cec0880a834704",
            "update_payload": "0237ffb1754a513b3e3d1ceaa8f05812b16ba4790f383dfd58b2ef62d7b53314",
            "oem_payload": "f6161989c74beded01075183b66c0e37013eeb58687b5ec69e7d58208b133d12",
        },
        "arm64": {
            "boot_image": "db37ee0c1202d4529be5aa4979e99d62883a19606780a44f029bfb365dac9624",
            "update_payload": "db77af6d61eaa6d873e8a3c65bfe09e7bf3367bacd8e1fe087fb8ab68db5d77f",
            "oem_payload": "8f361374375dc3ae1f7784f3135f9bd4a729b3a2c61e5aaf1da6800528c3a749",
        },
    },
    "kubernetes": {
        "amd64": {
            "kubeadm": "20654fd7c5155057af5c30b86c52c9ba169db6229eee6ac7abab4309df4172e7",
            "kubelet": "5a72c596c253ea0b0e5bcc6f29903fd41d1d542a7cadf3700c165a2a041a8d82",
            "kubectl": "7721f265e18709862655affba5343e85e1980639395d5754473dafaadcaa69e3",
        },
        "arm64": {
            "kubeadm": "b0dc5cf091373caf87d069dc3678e661464837e4f10156f1436bd35a9a7db06b",
            "kubelet": "6a66bc08d6c637fcea50c19063cf49e708fde1630a7f1d4ceca069a45a87e6f1",
            "kubectl": "420e6110e3ba7ee5a3927b5af868d18df17aae36b720529ffa4e9e945aa95450",
        },
    },
}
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
    "kubernetes_payload_digest",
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
        "kubernetes_payload_digest": artifacts["kubernetes_payload"]["digest"],
    }


def replacement_identity(base_identity: str, profile_revision: int) -> str:
    return canonical_digest(
        {
            "base_identity": base_identity,
            "profile_revision": profile_revision,
        }
    )


def validate_talos_baseline() -> None:
    for line in TALOS_BASELINE_PATH.read_text(encoding="utf-8").splitlines():
        expected, relative = line.split(maxsplit=1)
        path = ROOT / relative
        payload = path.read_bytes()
        if relative == "profiles/kubevirt/profile.yaml":
            profile = load_yaml(path)
            check(
                profile.get("demo_profiles")
                == {
                    "gpu-single-replica": {
                        "lifecycle": "demonstration-only",
                        "high_availability": False,
                        "node_selector": "ok-gpu",
                        "clone_target": {
                            "storage_class": "ok-storage-block-gpu-test",
                            "control_plane_boot_disk_capacity": "20Gi",
                            "worker_boot_disk_capacity": "30Gi",
                            "provisioner": "driver.longhorn.io",
                            "replica_count": 1,
                            "node_tag": "openkubes-gpu-demo",
                            "access_mode": "ReadWriteOnce",
                            "volume_mode": "Filesystem",
                            "reclaim_policy": "Delete",
                            "volume_binding_mode": "Immediate",
                            "allow_volume_expansion": True,
                            "kubevirt_feature_gates": ["ExpandDisks"],
                        },
                    }
                },
                "Talos GPU demo overlay is exact and separate from OS inputs",
            )
            text = payload.decode()
            text, count = re.subn(
                r"(?ms)^demo_profiles:\n.*?(?=^kernel_args:)",
                "",
                text,
                count=1,
            )
            check(
                count == 1,
                "Talos GPU demo overlay has one canonical YAML boundary",
            )
            payload = text.encode()
        actual = hashlib.sha256(payload).hexdigest()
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
    artifact_manifest = load_yaml(ARTIFACT_MANIFEST_PATH)
    publication_boundary = load_yaml(PUBLICATION_BOUNDARY_PATH)
    plan = PLAN_PATH.read_text(encoding="utf-8")
    candidate_text = CANDIDATE_PATH.read_text(encoding="utf-8")
    publication_record = PUBLICATION_RECORD_PATH.read_text(encoding="utf-8")
    runtime_record = RUNTIME_RECORD_PATH.read_text(encoding="utf-8")
    support_record = SUPPORT_DECISION_PATH.read_text(encoding="utf-8")
    production_profile = load_yaml(PRODUCTION_PROFILE_PATH)
    production_profile_text = PRODUCTION_PROFILE_PATH.read_text(encoding="utf-8")
    promotion_record = PROMOTION_RECORD_PATH.read_text(encoding="utf-8")
    publisher_text = PUBLISHER_PATH.read_text(encoding="utf-8")

    check(
        candidate["contract_ref"] == "ADR-Platform-016",
        "candidate references the unchanged ADR-016 contract",
    )
    check(
        candidate["metadata"]["status"] == "constrained-approved"
        and candidate["metadata"]["deployable"] is False
        and candidate["metadata"]["promotion_eligible"] is True,
        "candidate records the constrained decision but remains non-deployable",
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
    base_boot = boot["base_boot_image"]
    check(
        boot["file"]
        == "flatcar-4593.2.4-kubernetes-v1.34.1-amd64.qcow2"
        and boot["digest"] == EXPECTED_BOOT_DIGEST
        and boot["composition_digest"]
        == EXPECTED_GOLDEN_COMPOSITION_DIGEST
        and base_boot["file"] == "flatcar_production_kubevirt_image.qcow2"
        and base_boot["digest"] == EXPECTED_BASE_BOOT_DIGEST
        and (ROOT / base_boot["signature_evidence"]).is_file(),
        "KubeVirt golden image and signed base are independently pinned",
    )
    distribution = boot["runtime_distribution"]
    check(
        distribution["type"] == "platform-owned-pvc"
        and distribution["published"] is True
        and distribution["namespace"]
        and distribution["claim"],
        "golden image is published only to platform-scoped storage",
    )
    kubernetes_payload = candidate["artifacts"]["kubernetes_payload"]
    check(
        kubernetes_payload["delivery"] == "platform-owned-golden-image"
        and kubernetes_payload["published"] is True
        and kubernetes_payload["digest"] == EXPECTED_KUBERNETES_BUNDLE_DIGEST
        and kubernetes_payload["golden_image_digest"]
        == EXPECTED_BOOT_DIGEST
        and kubernetes_payload["composition_digest"]
        == EXPECTED_GOLDEN_COMPOSITION_DIGEST
        and kubernetes_payload["verification"] == "cosign-keyless-binaries",
        "verified Kubernetes payload is bound to the published golden image",
    )
    check(
        distribution["publication_record"]
        == str(PUBLICATION_RECORD_PATH.relative_to(ROOT))
        and kubernetes_payload["publication_record"]
        == str(PUBLICATION_RECORD_PATH.relative_to(ROOT))
        and PUBLICATION_RECORD_PATH.is_file(),
        "candidate publication state has a committed acceptance record",
    )

    flatcar_manifest = artifact_manifest["flatcar"]
    kubernetes_manifest = artifact_manifest["kubernetes"]
    golden_manifest = artifact_manifest["golden_images"]["amd64"]
    check(
        artifact_manifest["metadata"]["status"] == "adoption-input"
        and flatcar_manifest["version"] == "4593.2.4"
        and set(flatcar_manifest["architectures"]) == {"amd64", "arm64"}
        and set(kubernetes_manifest["architectures"]) == {"amd64", "arm64"},
        "artifact verification manifest covers pinned amd64 and arm64 inputs",
    )
    check(
        flatcar_manifest["image_signing"]["primary_fingerprint"]
        == "F88CFEDEFF29A5B4D9523864E25D9AED0593B34A"
        and flatcar_manifest["update_signing"]["key_sha256"]
        == "b6a8227f835a4a56988241eaeeda57a19ef5ff413c8533fd791827be2c15dd6c",
        "Flatcar image and update trust roots are pinned independently",
    )
    check(
        kubernetes_manifest["distribution"] == "signed-upstream-binaries"
        and kubernetes_manifest["sysext_release_status"]
        == "rejected-no-signature-or-release-attestation"
        and kubernetes_manifest["architectures"]["amd64"]["bundle_digest"]
        == EXPECTED_KUBERNETES_BUNDLE_DIGEST,
        "unsigned Kubernetes sysext is rejected and signed payload identity is pinned",
    )
    check(
        golden_manifest
        == {
            "provider": "kubevirt",
            "file": (
                "flatcar-4593.2.4-kubernetes-v1.34.1-amd64.qcow2"
            ),
            "sha256": EXPECTED_BOOT_DIGEST.removeprefix("sha256:"),
            "composition_digest": EXPECTED_GOLDEN_COMPOSITION_DIGEST,
            "install_root": "/opt/bin",
            "base_boot_image_digest": EXPECTED_BASE_BOOT_DIGEST,
            "kubernetes_bundle_digest": EXPECTED_KUBERNETES_BUNDLE_DIGEST,
            "reproducibility": {
                "complete_builds": 2,
                "byte_identical": True,
                "signed_usr_partitions_modified": False,
                "writable_root_payload": "/opt/bin",
            },
            "offline_boot": {
                "provider_transport": "cloudInitConfigDrive",
                "config_drive_layout": "openstack/latest",
                "external_network_allowed": False,
                "ssh_lifecycle_authority": False,
            },
        },
        "golden image composition and offline boot claims are exact pins",
    )
    observed_flatcar_digests = {
        arch: {
            artifact: config["sha256"]
            for artifact, config in values.items()
            if artifact in {"boot_image", "update_payload", "oem_payload"}
        }
        for arch, values in flatcar_manifest["architectures"].items()
    }
    observed_kubernetes_digests = {
        arch: values["binaries"]
        for arch, values in kubernetes_manifest["architectures"].items()
    }
    check(
        observed_flatcar_digests == EXPECTED_ARTIFACT_DIGESTS["flatcar"]
        and observed_kubernetes_digests == EXPECTED_ARTIFACT_DIGESTS["kubernetes"],
        "all architecture-specific artifact digests are fail-closed pins",
    )
    check(
        publication_boundary["metadata"]["status"] == "published"
        and {
            key: publication_boundary["target"][key]
            for key in (
                "provider",
                "namespace",
                "persistent_volume_claim",
                "ownership_label",
                "storage_class",
                "capacity",
                "volume_mode",
                "access_mode",
            )
        }
        == {
            "provider": "kubevirt",
            "namespace": "ok-images",
            "persistent_volume_claim": (
                "flatcar-stable-4593-2-4-amd64-kubevirt"
            ),
            "ownership_label": "ok-linux.openkubes.io/ticket=OK-125",
            "storage_class": "ok-storage-block",
            "capacity": "15Gi",
            "volume_mode": "Filesystem",
            "access_mode": "ReadWriteOnce",
        }
        and publication_boundary["guards"]["cluster_mutation_implemented"]
        is True
        and publication_boundary["guards"]["namespace_must_be_absent"] is True
        and publication_boundary["guards"][
            "persistent_volume_claim_must_be_absent"
        ]
        is True
        and publication_boundary["guards"]["overwrite_allowed"] is False
        and publication_boundary["guards"]["delete_allowed"] is False,
        "KubeVirt publication remains create-only and fail-closed",
    )
    check(
        publication_boundary["source"]["golden_image_sha256"]
        == EXPECTED_BOOT_DIGEST.removeprefix("sha256:")
        and publication_boundary["source"]["composition_digest"]
        == EXPECTED_GOLDEN_COMPOSITION_DIGEST
        and publication_boundary["source"]["required_golden_image_evidence"]
        == "golden-image-amd64.json"
        and publication_boundary["source"]["required_offline_boot_evidence"]
        == "golden-qemu/result.json",
        "publication boundary requires the pinned build and boot evidence",
    )
    check(
        publication_boundary["storage_contract"]
        == {
            "provisioner": "driver.longhorn.io",
            "reclaim_policy": "Retain",
            "volume_binding_mode": "Immediate",
        }
        and publication_boundary["upload_proxy"]
        == {
            "namespace": "cdi",
            "service": "cdi-uploadproxy",
            "port": 443,
        }
        and publication_boundary["tooling"]
        == {
            "kubernetes_server_version": "v1.35.5+rke2r1",
            "cdi_version": "v1.65.0",
            "virtctl_version": "v1.8.1",
        },
        "publication storage, CDI, and target versions are exact pins",
    )
    check(
        publication_boundary["observed_publication"]
        == {
            "source_commit": (
                "ffcd8af60e7fe7370265522534cee68bfab7d009"
            ),
            "completed_at": "2026-07-29T13:15:16Z",
            "namespace_uid": "e16c2481-ad2e-494e-9106-8eddbaabfc5d",
            "persistent_volume_claim_uid": (
                "8e2a4094-3ef1-437f-b4e1-b9b2fb511119"
            ),
            "persistent_volume_claim_phase": "Bound",
            "cdi_upload_phase": "Succeeded",
            "overwrite_attempted": False,
            "delete_attempted": False,
        }
        and all(
            term in publication_record
            for term in (
                EXPECTED_BOOT_DIGEST,
                EXPECTED_GOLDEN_COMPOSITION_DIGEST,
                "G1 Kubernetes bootstrap to Node Ready: `NOT_TESTED`",
                "G3 provider-scoped bootstrap Secret injection: `NOT_TESTED`",
                "G5 Flatcar-on-KubeVirt support decision: `NOT_DECIDED`",
                "No secret value",
            )
        ),
        "published PVC identity is recorded without promoting runtime gates",
    )
    check(
        'os.environ.get("OK125_APPLY") != "yes"' in publisher_text
        and '["create", "-f", "-", "-o", "json"]' in publisher_text
        and '"--no-create"' in publisher_text
        and '["apply"' not in publisher_text
        and '["patch"' not in publisher_text
        and '["delete"' not in publisher_text
        and '["replace"' not in publisher_text
        and "shell=True" not in publisher_text,
        "publisher is explicit-confirmation create-only automation",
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
        "G1_kubernetes_node_ready": "PASS",
        "G2_day2_node_replacement": "PASS",
        "G3_provider_scoped_bootstrap_secret": "PASS",
        "G4_arm64_boot_update_rollback": "NOT_APPLICABLE",
        "G5_flatcar_kubevirt_support_decision": "CONSTRAINED_ACCEPTED",
    }
    check(
        gates == expected_gates,
        "runtime PASS and architecture-decision claims remain distinct",
    )
    check(
        candidate["runtime_evidence"]
        == {
            "acceptance_record": (
                "docs/adoption/OK-125/runtime-acceptance-record.md"
            ),
            "completed_at": "2026-07-29T17:26:24Z",
            "ok_cluster_g1_g3_commit": (
                "615feb304d576a0cc05edb2adcc4418ba5527474"
            ),
            "ok_cluster_g2_commit": (
                "74267236cb5752bb7e1f521b3a5eab3c95d1e49b"
            ),
            "cleanup_status": "PASS",
        }
        and all(
            term in runtime_record
            for term in (
                "G1 Kubernetes bootstrap to Node Ready: `PASS`",
                "G2 Day-2 node replacement, expected failure, and revert: `PASS`",
                "G3 provider-scoped bootstrap Secret injection: `PASS`",
                "G4 representative ARM64 boot/update/rollback: `NOT_APPLICABLE`",
                "G5 Flatcar-on-KubeVirt support decision: `CONSTRAINED_ACCEPTED`",
                "workload API unavailable for 17 seconds",
                "mutable Machine labels were not accepted",
                "original UID",
            )
        ),
        "G1-G3 PASS claims are bound to the curated runtime and cleanup record",
    )
    support = candidate["support_decision"]
    check(
        support
        == {
            "outcome": "constrained",
            "decision_ref": str(SUPPORT_DECISION_PATH.relative_to(ROOT)),
            "decided_at": "2026-07-30",
            "upstream_support_class": (
                "community-support-no-kubevirt-release-tests"
            ),
            "operational_risk_owner": {
                "organization": (
                    "Kubernauts / OpenKubes Platform Engineering"
                ),
                "accountable": "Arash Kaffamanesh",
            },
            "envelope": {
                "flatcar_channel": "stable",
                "flatcar_version": "4593.2.4",
                "architectures": ["amd64"],
                "provider": "kubevirt",
                "kubernetes_versions": ["v1.34.1"],
                "capi_version": "v1.13.3",
                "capk_version": "v0.11.2",
                "kubevirt_version": "v1.8.1",
                "cilium_version": "1.19.6",
                "runtime_validated_topology": (
                    "one-control-plane-one-worker"
                ),
                "continuous_control_plane_api_slo": False,
            },
            "lifecycle": {
                "os_change": (
                    "immutable-identity-bound-node-replacement"
                ),
                "failed_replacement": (
                    "revert-declared-template-references"
                ),
                "in_place_update_authority": False,
            },
            "exclusions": [
                "arm64",
                "baremetal-and-edge",
                "providers-other-than-kubevirt",
                "unvalidated-ha-or-scaled-topologies",
                "unpinned-component-versions",
                "ssh-or-imperative-guest-maintenance",
            ],
            "ordinary_lifecycle_enabled": True,
        },
        "G4 and G5 are bound to the exact amd64 constrained envelope",
    )
    check(
        candidate["promotion"]
        == {
            "status": "ENABLED_CONSTRAINED",
            "profile_ref": str(PRODUCTION_PROFILE_PATH.relative_to(ROOT)),
            "record_ref": str(PROMOTION_RECORD_PATH.relative_to(ROOT)),
            "historical_candidate_deployable": False,
        }
        and PROMOTION_RECORD_PATH.is_file(),
        "candidate promotion points to a distinct production profile and record",
    )
    check(
        all(
            term in promotion_record
            for term in (
                "**Deployment:** `ENABLED_CONSTRAINED`",
                "profiles/flatcar-kubevirt/profile.yaml",
                "explicit management kubeconfig",
                "locally available Cilium 1.19.6 chart",
                "clean, pushed `ok-linux` and `ok-cluster`",
                "does not mutate a live cluster",
                "ADR-Platform-016 is unchanged",
                "Talos profile inputs and lifecycle behavior are unchanged",
            )
        ),
        "promotion record preserves explicit activation and ownership boundaries",
    )
    check(
        production_profile["apiVersion"] == "ok-linux.openkubes.io/v1alpha1"
        and production_profile["kind"] == "OSImplementationProfile"
        and production_profile["metadata"]
        == {
            "name": "flatcar-kubevirt",
            "status": "production-constrained",
            "deployable": True,
        }
        and production_profile["contract_ref"] == candidate["contract_ref"]
        and production_profile["decision_ref"]
        == str(SUPPORT_DECISION_PATH.relative_to(ROOT))
        and production_profile["evidence_ref"]
        == str(RUNTIME_RECORD_PATH.relative_to(ROOT))
        and production_profile["implementation"]
        == candidate["implementation"],
        "production profile is distinct, deployable, and contract-bound",
    )
    expected_production_artifacts = {
        "boot_image": {
            "file": candidate["artifacts"]["boot_image"]["file"],
            "digest": candidate["artifacts"]["boot_image"]["digest"],
            "composition_digest": candidate["artifacts"]["boot_image"][
                "composition_digest"
            ],
            "runtime_distribution": candidate["artifacts"]["boot_image"][
                "runtime_distribution"
            ],
        },
        "kubernetes_payload": {
            "version": candidate["artifacts"]["kubernetes_payload"]["version"],
            "digest": candidate["artifacts"]["kubernetes_payload"]["digest"],
            "delivery": candidate["artifacts"]["kubernetes_payload"]["delivery"],
        },
    }
    check(
        production_profile["artifacts"] == expected_production_artifacts
        and production_profile["bootstrap"] == candidate["bootstrap"]
        and production_profile["lifecycle"]
        == {
            **candidate["lifecycle"],
            "in_place_update_authority": False,
        }
        and production_profile["identity"]
        == {
            "algorithm": candidate["identity"]["algorithm"],
            "digest": candidate["identity"]["digest"],
            "profile_revision": 5,
        },
        "production profile preserves verified inputs with a new provider revision",
    )
    check(
        production_profile["support_envelope"]
        == {
            "decision": "constrained",
            "architecture": "amd64",
            "provider": "kubevirt",
            "flatcar_channel": "stable",
            "flatcar_version": "4593.2.4",
            "kubernetes_version": "v1.34.1",
            "capi_version": "v1.13.3",
            "capk_version": "v0.11.2",
            "kubevirt_version": "v1.8.1",
            "cilium_version": "1.19.6",
            "clone_target": {
                "storage_class": "ok-storage-block",
                "boot_disk_capacity": "50Gi",
                "provisioner": "driver.longhorn.io",
                "access_mode": "ReadWriteOnce",
                "volume_mode": "Filesystem",
                "reclaim_policy": "Retain",
                "volume_binding_mode": "Immediate",
                "allow_volume_expansion": True,
                "kubevirt_feature_gates": ["ExpandDisks"],
            },
            "runtime_validated_topology": {
                "control_plane_replicas": 1,
                "worker_replicas": 1,
            },
            "continuous_control_plane_api_slo": False,
            "exclusions": support["exclusions"],
        },
        "production support envelope remains exact and amd64-only",
    )
    check(
        production_profile["demo_profiles"]
        == {
            "gpu-single-replica": {
                "lifecycle": "demonstration-only",
                "high_availability": False,
                "node_selector": "ok-gpu",
                "clone_target": {
                    "storage_class": "ok-storage-block-gpu-test",
                    "control_plane_boot_disk_capacity": "20Gi",
                    "worker_boot_disk_capacity": "30Gi",
                    "provisioner": "driver.longhorn.io",
                    "replica_count": 1,
                    "node_tag": "openkubes-gpu-demo",
                    "access_mode": "ReadWriteOnce",
                    "volume_mode": "Filesystem",
                    "reclaim_policy": "Delete",
                    "volume_binding_mode": "Immediate",
                    "allow_volume_expansion": True,
                    "kubevirt_feature_gates": ["ExpandDisks"],
                },
            }
        },
        "GPU demo profile is exact, non-HA, disposable, and ok-gpu-bound",
    )
    check(
        SUPPORT_DECISION_PATH.is_file()
        and all(
            term in support_record
            for term in (
                "**Decision:** Constrained",
                "community support",
                "release tests do not run",
                "Accountable owner:** Arash Kaffamanesh",
                "17-second workload API interruption",
                "ARM64",
                "## Revalidation triggers",
                "ordinary `ok-cluster` lifecycle path",
                "ADR-Platform-016",
                "Talos remains the default and is unchanged",
            )
        ),
        "G5 ADR records upstream limits, risk ownership, and revalidation",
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
        not any(
            re.search(
                pattern,
                candidate_text
                + "\n"
                + runtime_record
                + "\n"
                + support_record
                + "\n"
                + production_profile_text
                + "\n"
                + promotion_record,
            )
            for pattern in secret_patterns
        ),
        "candidate and decision records contain no secret or authorized-key value",
    )

    expected_plan_terms = (
        "make ok125-static",
        "make ok125-evidence",
        "make ok125-golden-image",
        "make ok125-golden-qemu",
        "make ok125-render",
        "KubeadmBootstrapFormatIgnition",
        "virtualMachineBootstrapCheck.checkStrategy: none",
        "The G5 decision did not itself enable production deployment",
    )
    check(
        all(term in plan for term in expected_plan_terms),
        "executable evidence plan retains its fail-closed guardrails",
    )
    check(
        AGGREGATOR_PATH.is_file()
        and "ENABLED_CONSTRAINED"
        in AGGREGATOR_PATH.read_text(encoding="utf-8")
        and "NOT_APPLICABLE" in AGGREGATOR_PATH.read_text(encoding="utf-8")
        and "CONSTRAINED_ACCEPTED"
        in AGGREGATOR_PATH.read_text(encoding="utf-8"),
        "public evidence aggregator separates decision from deployment",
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
    replacement = candidate["g2_replacement_candidates"]
    healthy = replacement["healthy"]
    unhealthy = replacement["deliberately_unhealthy"]
    check(
        replacement["status"] == "test-only"
        and replacement["deployable"] is False
        and replacement["identity_inputs"]
        == ["base_identity", "profile_revision"]
        and replacement["baseline"]
        == {
            "profile_revision": 1,
            "identity": computed_identity,
        },
        "G2 replacement candidates remain test-only and identity-bound",
    )
    check(
        healthy["profile_revision"] == 2
        and healthy["semantic_delta"]
        == "report-declared-os-identity-on-node"
        and healthy["identity"]
        == replacement_identity(computed_identity, 2)
        and unhealthy["profile_revision"] == 3
        and unhealthy["semantic_delta"]
        == "test-only-unhealthy-replacement"
        and unhealthy["identity"]
        == replacement_identity(computed_identity, 3)
        and healthy["identity"] != unhealthy["identity"],
        "G2 healthy and deliberately unhealthy profile identities are canonical",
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
