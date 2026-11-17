#!/usr/bin/env python3
"""Verify and create-only publish the pinned OK-130 Talos KubeVirt image."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
PROFILE_PATH = ROOT / "profiles" / "kubevirt" / "profile.yaml"
EVIDENCE_DIR = ROOT / "docs" / "adoption" / "OK-130" / ".evidence"
EXPECTED = {
    "version": "v1.9.6",
    "schematic_id": (
        "ce4c980550dd2ab1b17bbf2b08801c7eb59418eafe8f279833297925d67c7515"
    ),
    "architecture": "amd64",
    "platform": "openstack",
    "format": "qcow2",
    "filename": "openstack-amd64.qcow2",
    "size_bytes": 98861056,
    "sha256": (
        "11d7cbe34417199e6bad2fe455b79eb4e6c5e51d455be561aa686d317bf2b364"
    ),
    "identity": (
        "sha256:bd10742249caf9437168b59f119f42834cb313597dc10a4310629be78723a1e7"
    ),
    "namespace": "ok-images",
    "claim": "talos-v1-9-6-ce4c980550dd-11d7cbe34417-amd64",
    "storage_class": "ok-storage-block",
    "capacity": "2Gi",
}
EXPECTED_PROVIDER_PROFILES = {
    "default": "ok-infra",
    "profiles": {
        name: {
            "lifecycle": "production",
            "node_selector": name,
            "preserve_legacy_template_names": name == "ok-infra",
            "clone_target": {
                "storage_class": "ok-storage-block",
                "provisioner": "driver.longhorn.io",
                "replica_count": 2,
                "access_mode": "ReadWriteOnce",
                "volume_mode": "Filesystem",
                "reclaim_policy": "Retain",
                "volume_binding_mode": "Immediate",
                "allow_volume_expansion": True,
                "snapshot_class": "ok-storage-block-snapshot",
                "snapshot_type": "snap",
                "kubevirt_feature_gates": ["ExpandDisks"],
            },
        }
        for name in ("ok-infra", "ok-gpu")
    },
}
EXPECTED_PROVIDER_PROFILES["profiles"]["ok-gpu-single-replica"] = {
    "lifecycle": "development-demo",
    "node_selector": "ok-gpu",
    "preserve_legacy_template_names": False,
    "clone_target": {
        "storage_class": "ok-storage-block-gpu-test",
        "provisioner": "driver.longhorn.io",
        "replica_count": 1,
        "node_tag": "openkubes-gpu-demo",
        "access_mode": "ReadWriteOnce",
        "volume_mode": "Filesystem",
        "reclaim_policy": "Delete",
        "volume_binding_mode": "Immediate",
        "allow_volume_expansion": True,
        "snapshot_class": "ok-storage-block-snapshot",
        "snapshot_type": "snap",
        "kubevirt_feature_gates": ["ExpandDisks"],
    },
}


class GoldenImageError(RuntimeError):
    """The requested operation is outside the reviewed OK-130 boundary."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        value = yaml.safe_load(stream)
    if not isinstance(value, dict):
        raise GoldenImageError(f"expected YAML mapping: {path}")
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    input_value: str | None = None,
    expected: tuple[int, ...] = (0,),
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        input=input_value,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in expected:
        detail = result.stderr.strip() or result.stdout.strip()
        raise GoldenImageError(
            f"{' '.join(command[:4])} exited {result.returncode}: "
            f"{detail or 'no diagnostic'}"
        )
    return result


def kubectl(
    binary: str,
    kubeconfig: Path,
    arguments: list[str],
    *,
    expected: tuple[int, ...] = (0,),
) -> subprocess.CompletedProcess[str]:
    return run(
        [binary, "--kubeconfig", str(kubeconfig), *arguments],
        expected=expected,
    )


def kubectl_json(
    binary: str, kubeconfig: Path, arguments: list[str]
) -> dict:
    return json.loads(
        kubectl(binary, kubeconfig, [*arguments, "-o", "json"]).stdout
    )


def identity_material(profile: dict) -> str:
    talos = profile["talos"]
    artifact = talos["boot_artifact"]
    return "|".join(
        (
            "talos",
            talos["version"],
            talos["schematic_id"],
            artifact["architecture"],
            artifact["filename"],
            f"sha256:{artifact['sha256']}",
        )
    )


def golden_claim(profile: dict) -> str:
    talos = profile["talos"]
    artifact = talos["boot_artifact"]
    version = str(talos["version"]).lower().replace(".", "-")
    return (
        f"talos-{version}-{str(talos['schematic_id'])[:12]}-"
        f"{str(artifact['sha256'])[:12]}-{artifact['architecture']}"
    )


def validate_profile(profile: dict) -> dict:
    talos = profile.get("talos", {})
    artifact = talos.get("boot_artifact", {})
    golden = artifact.get("golden_image", {})
    expected_url = (
        "https://factory.talos.dev/image/"
        f"{EXPECTED['schematic_id']}/{EXPECTED['version']}/"
        f"{EXPECTED['filename']}"
    )
    observed = {
        "version": talos.get("version"),
        "schematic_id": talos.get("schematic_id"),
        "architecture": artifact.get("architecture"),
        "platform": artifact.get("platform"),
        "format": artifact.get("format"),
        "filename": artifact.get("filename"),
        "size_bytes": artifact.get("size_bytes"),
        "sha256": artifact.get("sha256"),
        "identity": artifact.get("identity"),
        "namespace": golden.get("namespace"),
        "claim": golden.get("claim"),
        "storage_class": golden.get("storage_class"),
        "capacity": golden.get("capacity"),
    }
    if observed != EXPECTED:
        raise GoldenImageError(
            f"Talos KubeVirt artifact profile differs from OK-130: {observed}"
        )
    if artifact.get("url") != expected_url:
        raise GoldenImageError("artifact URL is not canonical")
    if golden.get("claim") != golden_claim(profile):
        raise GoldenImageError(
            "Golden PVC name does not encode its immutable identity"
        )
    if golden.get("access_mode") != "ReadWriteOnce":
        raise GoldenImageError("Golden PVC access mode must be ReadWriteOnce")
    if golden.get("volume_mode") != "Filesystem":
        raise GoldenImageError("Golden PVC volume mode must be Filesystem")
    if talos.get("provider_profiles") != EXPECTED_PROVIDER_PROFILES:
        raise GoldenImageError(
            "Talos KubeVirt provider profiles differ from the reviewed "
            "OK-136 scheduling/storage contract"
        )
    computed = "sha256:" + hashlib.sha256(
        identity_material(profile).encode()
    ).hexdigest()
    if computed != EXPECTED["identity"]:
        raise GoldenImageError(
            f"derived identity mismatch: {computed}"
        )
    return artifact


def verify_artifact(path: Path, artifact: dict) -> dict:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise GoldenImageError(f"artifact does not exist: {resolved}")
    observed_size = resolved.stat().st_size
    observed_digest = sha256(resolved)
    if observed_size != artifact["size_bytes"]:
        raise GoldenImageError(
            f"artifact size mismatch: {observed_size}"
        )
    if observed_digest != artifact["sha256"]:
        raise GoldenImageError(
            f"artifact digest mismatch: sha256:{observed_digest}"
        )
    return {
        "path": str(resolved),
        "bytes": observed_size,
        "sha256": f"sha256:{observed_digest}",
        "identity": artifact["identity"],
    }


def git_state() -> dict[str, object]:
    commit = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    clean = not bool(run(["git", "status", "--porcelain"]).stdout.strip())
    pushed = bool(
        run(["git", "branch", "-r", "--contains", "HEAD"]).stdout.strip()
    )
    return {"commit": commit, "clean": clean, "pushed": pushed}


def management_preflight(
    kubeconfig: Path, artifact: dict, local: dict
) -> dict:
    kubectl_bin = shutil.which("kubectl")
    virtctl_bin = shutil.which("virtctl")
    if not kubectl_bin or not virtctl_bin:
        raise GoldenImageError("kubectl and virtctl are required")
    if not kubeconfig.is_file():
        raise GoldenImageError(
            f"explicit kubeconfig does not exist: {kubeconfig}"
        )
    golden = artifact["golden_image"]
    storage = kubectl_json(
        kubectl_bin,
        kubeconfig,
        ["get", "storageclass", golden["storage_class"]],
    )
    if (
        storage.get("provisioner") != "driver.longhorn.io"
        or storage.get("reclaimPolicy") != "Retain"
        or storage.get("volumeBindingMode") != "Immediate"
        or storage.get("parameters", {}).get("numberOfReplicas") != "2"
    ):
        raise GoldenImageError("ok-storage-block contract differs")
    namespace = kubectl_json(
        kubectl_bin,
        kubeconfig,
        ["get", "namespace", golden["namespace"]],
    )
    if namespace.get("status", {}).get("phase") != "Active":
        raise GoldenImageError("ok-images namespace is not Active")
    existing = kubectl(
        kubectl_bin,
        kubeconfig,
        [
            "-n",
            golden["namespace"],
            "get",
            "pvc",
            golden["claim"],
            "-o",
            "name",
        ],
        expected=(0, 1),
    )
    if existing.returncode == 0:
        raise GoldenImageError(
            f"immutable identity already exists: "
            f"{golden['namespace']}/{golden['claim']}"
        )
    if "NotFound" not in existing.stderr:
        raise GoldenImageError("PVC absence could not be established")
    upload_proxy = kubectl_json(
        kubectl_bin,
        kubeconfig,
        ["-n", "cdi", "get", "service", "cdi-uploadproxy"],
    )
    if (
        upload_proxy.get("spec", {}).get("type") != "ClusterIP"
        or not upload_proxy.get("spec", {}).get("ports")
    ):
        raise GoldenImageError("CDI upload proxy is not ready")
    return {
        "artifact": local,
        "storage_class": golden["storage_class"],
        "namespace_uid": namespace["metadata"]["uid"],
        "target_absent": True,
        "kubectl": str(Path(kubectl_bin).resolve()),
        "virtctl": str(Path(virtctl_bin).resolve()),
    }


def write_evidence(name: str, payload: dict) -> Path:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE_DIR / name
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def write_publication_failure(
    *,
    stage: str,
    error: Exception,
    state: dict[str, object],
    preflight: dict,
    golden: dict,
    created_uid: str,
    started: float,
) -> Path:
    """Record a partial publication without mutating or hiding its PVC."""
    return write_evidence(
        "publication-failure.json",
        {
            "schema_version": 1,
            "suite": "OK-130-talos-golden-image",
            "status": "FAIL",
            "mode": "cold-publication",
            "completed_at": now(),
            "source_commit": state["commit"],
            "artifact": preflight["artifact"],
            "failure": {
                "stage": stage,
                "error_type": type(error).__name__,
                "message": str(error),
            },
            "target": {
                "namespace": golden["namespace"],
                "claim": golden["claim"],
                "uid": created_uid,
            },
            "mutation_attempted": True,
            "overwrite_attempted": False,
            "delete_attempted": False,
            "automatic_cleanup_attempted": False,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        },
    )


def publish(
    kubeconfig: Path,
    artifact_path: Path,
    profile: dict,
    artifact: dict,
    preflight: dict,
) -> dict:
    if os.environ.get("OK130_APPLY") != "yes":
        raise GoldenImageError("publication requires OK130_APPLY=yes")
    state = git_state()
    if not state["clean"] or not state["pushed"]:
        raise GoldenImageError(
            f"publication requires clean, pushed ok-linux source: {state}"
        )
    golden = artifact["golden_image"]
    kubectl_bin = preflight["kubectl"]
    virtctl_bin = preflight["virtctl"]
    manifest = {
        "apiVersion": "v1",
        "kind": "PersistentVolumeClaim",
        "metadata": {
            "name": golden["claim"],
            "namespace": golden["namespace"],
            "labels": {
                "app.kubernetes.io/managed-by": "ok-linux",
                "ok-linux.openkubes.io/purpose": "talos-golden-image",
                "ok-linux.openkubes.io/ticket": "OK-130",
            },
            "annotations": {
                "cdi.kubevirt.io/storage.upload.target": "",
                "cdi.kubevirt.io/storage.contentType": "kubevirt",
                "ok-linux.openkubes.io/image-sha256": (
                    f"sha256:{artifact['sha256']}"
                ),
                "ok-linux.openkubes.io/os-identity": artifact["identity"],
                "ok-linux.openkubes.io/talos-version": (
                    profile["talos"]["version"]
                ),
                "ok-linux.openkubes.io/talos-schematic": (
                    profile["talos"]["schematic_id"]
                ),
                "ok-linux.openkubes.io/source-url": artifact["url"],
                "ok-linux.openkubes.io/source-commit": state["commit"],
            },
        },
        "spec": {
            "accessModes": [golden["access_mode"]],
            "volumeMode": golden["volume_mode"],
            "storageClassName": golden["storage_class"],
            "resources": {"requests": {"storage": golden["capacity"]}},
        },
    }
    port = int(os.environ.get("OK130_UPLOAD_PORT", "18444"))
    if port < 1024 or port > 65535:
        raise GoldenImageError("OK130_UPLOAD_PORT must be 1024..65535")
    started = time.monotonic()
    create = run(
        [
            kubectl_bin,
            "--kubeconfig",
            str(kubeconfig),
            "create",
            "-f",
            "-",
            "-o",
            "json",
        ],
        input_value=yaml.safe_dump(manifest, sort_keys=False),
    )
    created = json.loads(create.stdout)
    created_uid = created["metadata"]["uid"]
    create_seconds = time.monotonic() - started

    log_dir = EVIDENCE_DIR / "publication"
    log_dir.mkdir(parents=True, exist_ok=True)
    port_log_path = log_dir / "port-forward.log"
    port_forward: subprocess.Popen[str] | None = None
    port_log = None
    try:
        port_log = port_log_path.open("w", encoding="utf-8")
        port_forward = subprocess.Popen(
            [
                kubectl_bin,
                "--kubeconfig",
                str(kubeconfig),
                "-n",
                "cdi",
                "port-forward",
                "service/cdi-uploadproxy",
                f"{port}:443",
                "--address",
                "127.0.0.1",
            ],
            cwd=ROOT,
            stdout=port_log,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(30):
            if port_forward.poll() is not None:
                break
            port_log.flush()
            if (
                port_log_path.is_file()
                and "Forwarding from 127.0.0.1" in port_log_path.read_text(
                    encoding="utf-8"
                )
            ):
                break
            time.sleep(1)
        else:
            raise GoldenImageError("CDI upload-proxy port-forward timed out")
        if port_forward.poll() is not None:
            raise GoldenImageError("CDI upload-proxy port-forward failed")

        upload_started = time.monotonic()
        run(
            [
                virtctl_bin,
                "image-upload",
                "pvc",
                golden["claim"],
                "--namespace",
                golden["namespace"],
                "--no-create",
                "--image-path",
                str(artifact_path.expanduser().resolve()),
                "--uploadproxy-url",
                f"https://127.0.0.1:{port}",
                "--insecure",
                "--wait-secs",
                "900",
            ],
            env={**os.environ, "KUBECONFIG": str(kubeconfig)},
        )
        upload_seconds = time.monotonic() - upload_started
    except (GoldenImageError, OSError, ValueError) as error:
        path = write_publication_failure(
            stage="upload",
            error=error,
            state=state,
            preflight=preflight,
            golden=golden,
            created_uid=created_uid,
            started=started,
        )
        print(
            f"PARTIAL immutable PVC was not removed; evidence={path}",
            file=sys.stderr,
        )
        raise
    finally:
        if port_forward is not None and port_forward.poll() is None:
            port_forward.terminate()
            try:
                port_forward.wait(timeout=10)
            except subprocess.TimeoutExpired:
                port_forward.kill()
                port_forward.wait(timeout=5)
        if port_log is not None:
            port_log.close()

    try:
        observed = kubectl_json(
            kubectl_bin,
            kubeconfig,
            [
                "-n",
                golden["namespace"],
                "get",
                "pvc",
                golden["claim"],
            ],
        )
    except (
        GoldenImageError,
        KeyError,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as error:
        path = write_publication_failure(
            stage="post-upload-read",
            error=error,
            state=state,
            preflight=preflight,
            golden=golden,
            created_uid=created_uid,
            started=started,
        )
        print(
            f"PARTIAL immutable PVC was not removed; evidence={path}",
            file=sys.stderr,
        )
        raise
    metadata = observed.get("metadata", {})
    annotations = metadata.get("annotations", {})
    if (
        metadata.get("uid") != created_uid
        or observed.get("status", {}).get("phase") != "Bound"
        or annotations.get("cdi.kubevirt.io/storage.pod.phase") != "Succeeded"
        or annotations.get("ok-linux.openkubes.io/image-sha256")
        != f"sha256:{artifact['sha256']}"
        or annotations.get("ok-linux.openkubes.io/os-identity")
        != artifact["identity"]
    ):
        error = GoldenImageError(
            "published PVC does not match the immutable identity"
        )
        path = write_publication_failure(
            stage="post-upload-verify",
            error=error,
            state=state,
            preflight=preflight,
            golden=golden,
            created_uid=created_uid,
            started=started,
        )
        print(
            f"PARTIAL immutable PVC was not removed; evidence={path}",
            file=sys.stderr,
        )
        raise error
    result = {
        "schema_version": 1,
        "suite": "OK-130-talos-golden-image",
        "status": "PASS",
        "mode": "cold-publication",
        "completed_at": now(),
        "source_commit": state["commit"],
        "artifact": preflight["artifact"],
        "target": {
            "namespace": golden["namespace"],
            "claim": golden["claim"],
            "uid": created_uid,
            "phase": "Bound",
            "storage_class": golden["storage_class"],
        },
        "timings_seconds": {
            "pvc_create": round(create_seconds, 3),
            "upload_and_ready": round(upload_seconds, 3),
            "total_mutation": round(time.monotonic() - started, 3),
        },
        "overwrite_attempted": False,
        "delete_attempted": False,
        "automatic_cleanup_attempted": False,
    }
    path = write_evidence("publication.json", result)
    print(
        f"PASS published immutable {golden['namespace']}/{golden['claim']}; "
        f"evidence={path}"
    )
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--profile-test", action="store_true")
    action.add_argument("--verify-artifact")
    action.add_argument("--preflight", action="store_true")
    action.add_argument("--publish", action="store_true")
    parser.add_argument("--artifact")
    parser.add_argument("--kubeconfig")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    profile = load_yaml(PROFILE_PATH)
    artifact = validate_profile(profile)
    if args.profile_test:
        print(
            "PASS OK-130 Talos profile identity "
            f"{artifact['identity']}"
        )
        return 0
    artifact_value = args.verify_artifact or args.artifact
    if not artifact_value:
        raise GoldenImageError("--artifact is required")
    local = verify_artifact(Path(artifact_value), artifact)
    if args.verify_artifact:
        print(
            f"PASS {local['sha256']} {local['bytes']} bytes "
            f"identity={local['identity']}"
        )
        return 0
    if not args.kubeconfig:
        raise GoldenImageError("--kubeconfig is required")
    kubeconfig = Path(args.kubeconfig).expanduser().resolve()
    started_at = now()
    management = management_preflight(kubeconfig, artifact, local)
    evidence = {
        "schema_version": 1,
        "suite": "OK-130-talos-golden-image",
        "status": "PASS",
        "mode": "publication-preflight",
        "started_at": started_at,
        "completed_at": now(),
        "mutation_attempted": False,
        "profile": {
            "version": profile["talos"]["version"],
            "schematic_id": profile["talos"]["schematic_id"],
            "artifact": artifact["filename"],
            "identity": artifact["identity"],
        },
        "management": management,
    }
    if args.preflight:
        path = write_evidence("publication-preflight.json", evidence)
        print(f"PASS OK-130 publication preflight; evidence={path}")
        return 0
    publish(kubeconfig, Path(artifact_value), profile, artifact, management)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        GoldenImageError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
        yaml.YAMLError,
    ) as error:
        print(f"FAIL {error}", file=sys.stderr)
        raise SystemExit(1)
