#!/usr/bin/env python3
"""Create and populate the pinned OK-125 KubeVirt golden-image PVC once."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
BOUNDARY_PATH = ADOPTION / "publication-boundary.yaml"
CANDIDATE_PATH = ADOPTION / "flatcar-kubevirt-candidate.yaml"
PREFLIGHT = ROOT / "scripts" / "adoption" / "OK-125" / "publication_preflight.py"
RESULT_PATH = ADOPTION / ".evidence" / "publication.json"
LOG_DIR = ADOPTION / ".evidence" / "publication"
PORT_FORWARD_LOG = LOG_DIR / "port-forward.log"


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    input_value: str | None = None,
    check: bool = True,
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
    if check and result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()
        raise ValueError(f"{command[0]} {command[1]} failed: {detail}")
    return result


def kubectl(
    kubeconfig: Path,
    arguments: list[str],
    *,
    input_value: str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return run(
        ["kubectl", "--kubeconfig", str(kubeconfig), *arguments],
        input_value=input_value,
        check=check,
    )


def write_result(
    *,
    status: str,
    started_at: str,
    source_commit: str,
    image_digest: str,
    target: dict,
    checks: list[dict[str, str]],
    namespace_created: bool,
    pvc_created: bool,
    upload_completed: bool,
    namespace_uid: str | None = None,
    pvc_uid: str | None = None,
    pvc_phase: str | None = None,
    error: str | None = None,
) -> None:
    result: dict[str, object] = {
        "schema_version": 1,
        "suite": "OK-125-kubevirt-publication",
        "status": status,
        "scope": "create-only-platform-owned-golden-image",
        "started_at": started_at,
        "completed_at": now(),
        "source_commit": source_commit,
        "image_sha256": image_digest,
        "target": target,
        "checks": checks,
        "mutation_attempted": namespace_created or pvc_created,
        "namespace_created": namespace_created,
        "pvc_created": pvc_created,
        "upload_completed": upload_completed,
        "namespace_uid": namespace_uid,
        "pvc_uid": pvc_uid,
        "pvc_phase": pvc_phase,
        "overwrite_attempted": False,
        "delete_attempted": False,
        "automatic_cleanup_attempted": False,
    }
    if error:
        result["error"] = error
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(result, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    started_at = now()
    boundary = load_yaml(BOUNDARY_PATH)
    candidate = load_yaml(CANDIDATE_PATH)
    source_commit = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    image_digest = candidate["artifacts"]["boot_image"]["digest"]
    target_config = boundary["target"]
    namespace = target_config["namespace"]
    claim = target_config["persistent_volume_claim"]
    target = {
        "provider": target_config["provider"],
        "namespace": namespace,
        "persistent_volume_claim": claim,
        "storage_class": target_config["storage_class"],
        "capacity": target_config["capacity"],
        "volume_mode": target_config["volume_mode"],
        "access_mode": target_config["access_mode"],
    }
    checks: list[dict[str, str]] = []
    namespace_created = False
    pvc_created = False
    upload_completed = False
    namespace_uid: str | None = None
    pvc_uid: str | None = None
    pvc_phase: str | None = None
    port_forward: subprocess.Popen[str] | None = None
    port_log = None

    try:
        preflight = run(
            [sys.executable, str(PREFLIGHT)],
            env=os.environ.copy(),
            check=False,
        )
        preflight_passed = preflight.returncode == 0
        checks.append(
            {
                "check": "local publication preflight passes",
                "status": "PASS" if preflight_passed else "FAIL",
            }
        )
        if not preflight_passed:
            detail = (preflight.stdout + preflight.stderr).strip()
            raise ValueError(f"publication preflight blocked: {detail}")

        if os.environ.get("OK125_APPLY") != "yes":
            raise ValueError(
                "OK125_APPLY=yes is required before any cluster mutation"
            )
        checks.append(
            {
                "check": "explicit one-time mutation confirmation is present",
                "status": "PASS",
            }
        )

        kubeconfig_value = os.environ.get("OK125_KUBECONFIG", "")
        kubeconfig = Path(kubeconfig_value).expanduser()
        port = int(os.environ.get("OK125_UPLOAD_PORT", "18443"))
        if port < 1024 or port > 65535:
            raise ValueError("OK125_UPLOAD_PORT must be between 1024 and 65535")

        virtctl_version = run(["virtctl", "version", "--client"]).stdout
        if boundary["tooling"]["virtctl_version"] not in virtctl_version:
            raise ValueError("virtctl version differs from publication boundary")
        checks.append(
            {"check": "virtctl version is pinned", "status": "PASS"}
        )

        server = json.loads(
            kubectl(kubeconfig, ["version", "-o", "json"]).stdout
        )
        if (
            server["serverVersion"]["gitVersion"]
            != boundary["tooling"]["kubernetes_server_version"]
        ):
            raise ValueError(
                "Kubernetes server version differs from publication boundary"
            )
        checks.append(
            {
                "check": "Kubernetes target version is pinned",
                "status": "PASS",
            }
        )

        storage_class = json.loads(
            kubectl(
                kubeconfig,
                [
                    "get",
                    "storageclass",
                    target_config["storage_class"],
                    "-o",
                    "json",
                ],
            ).stdout
        )
        expected_storage = boundary["storage_contract"]
        if not (
            storage_class["provisioner"] == expected_storage["provisioner"]
            and storage_class["reclaimPolicy"]
            == expected_storage["reclaim_policy"]
            and storage_class["volumeBindingMode"]
            == expected_storage["volume_binding_mode"]
        ):
            raise ValueError("storage class differs from publication boundary")
        checks.append(
            {"check": "storage contract is exact", "status": "PASS"}
        )

        upload_proxy = json.loads(
            kubectl(
                kubeconfig,
                [
                    "get",
                    "service",
                    "-n",
                    boundary["upload_proxy"]["namespace"],
                    boundary["upload_proxy"]["service"],
                    "-o",
                    "json",
                ],
            ).stdout
        )
        if not (
            upload_proxy["metadata"]["labels"].get(
                "operator.cdi.kubevirt.io/createVersion"
            )
            == boundary["tooling"]["cdi_version"]
            and upload_proxy["spec"]["type"] == "ClusterIP"
            and upload_proxy["spec"]["ports"][0]["port"]
            == boundary["upload_proxy"]["port"]
        ):
            raise ValueError("CDI upload proxy differs from publication boundary")
        checks.append(
            {"check": "CDI upload proxy is pinned", "status": "PASS"}
        )

        existing_namespace = kubectl(
            kubeconfig,
            ["get", "namespace", namespace, "-o", "name"],
            check=False,
        )
        if existing_namespace.returncode == 0:
            raise ValueError(
                f"namespace already exists; create-only refusal: {namespace}"
            )
        if "NotFound" not in existing_namespace.stderr:
            raise ValueError(
                "namespace absence could not be established: "
                + existing_namespace.stderr.strip()
            )
        checks.append(
            {
                "check": "target namespace does not exist",
                "status": "PASS",
            }
        )

        image_file = (
            ADOPTION
            / ".tools"
            / "golden-amd64"
            / candidate["artifacts"]["boot_image"]["file"]
        )
        namespace_manifest = {
            "apiVersion": "v1",
            "kind": "Namespace",
            "metadata": {
                "name": namespace,
                "labels": {
                    "ok-linux.openkubes.io/ticket": "OK-125",
                    "app.kubernetes.io/managed-by": "ok-linux",
                },
            },
        }
        created_namespace = json.loads(
            kubectl(
                kubeconfig,
                ["create", "-f", "-", "-o", "json"],
                input_value=yaml.safe_dump(
                    namespace_manifest,
                    sort_keys=False,
                ),
            ).stdout
        )
        namespace_created = True
        namespace_uid = created_namespace["metadata"]["uid"]

        pvc_manifest = {
            "apiVersion": "v1",
            "kind": "PersistentVolumeClaim",
            "metadata": {
                "name": claim,
                "namespace": namespace,
                "labels": {
                    "ok-linux.openkubes.io/ticket": "OK-125",
                    "ok-linux.openkubes.io/purpose": "golden-image",
                    "app.kubernetes.io/managed-by": "ok-linux",
                },
                "annotations": {
                    "cdi.kubevirt.io/storage.upload.target": "",
                    "cdi.kubevirt.io/storage.contentType": "kubevirt",
                    "ok-linux.openkubes.io/image-sha256": image_digest,
                    "ok-linux.openkubes.io/composition-digest": (
                        boundary["source"]["composition_digest"]
                    ),
                    "ok-linux.openkubes.io/source-commit": source_commit,
                },
            },
            "spec": {
                "accessModes": [target_config["access_mode"]],
                "volumeMode": target_config["volume_mode"],
                "storageClassName": target_config["storage_class"],
                "resources": {
                    "requests": {"storage": target_config["capacity"]}
                },
            },
        }
        created_pvc = json.loads(
            kubectl(
                kubeconfig,
                ["create", "-f", "-", "-o", "json"],
                input_value=yaml.safe_dump(pvc_manifest, sort_keys=False),
            ).stdout
        )
        pvc_created = True
        pvc_uid = created_pvc["metadata"]["uid"]

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        port_log = PORT_FORWARD_LOG.open("w", encoding="utf-8")
        port_forward = subprocess.Popen(
            [
                "kubectl",
                "--kubeconfig",
                str(kubeconfig),
                "-n",
                boundary["upload_proxy"]["namespace"],
                "port-forward",
                f"service/{boundary['upload_proxy']['service']}",
                f"{port}:{boundary['upload_proxy']['port']}",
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
            if "Forwarding from 127.0.0.1" in PORT_FORWARD_LOG.read_text(
                encoding="utf-8"
            ):
                break
            time.sleep(1)
        else:
            raise ValueError("CDI upload-proxy port-forward timed out")
        if port_forward.poll() is not None:
            raise ValueError(
                "CDI upload-proxy port-forward failed: "
                + PORT_FORWARD_LOG.read_text(encoding="utf-8").strip()
            )

        virtctl_env = {**os.environ, "KUBECONFIG": str(kubeconfig)}
        upload = run(
            [
                "virtctl",
                "image-upload",
                "pvc",
                claim,
                "--namespace",
                namespace,
                "--no-create",
                "--image-path",
                str(image_file),
                "--uploadproxy-url",
                f"https://127.0.0.1:{port}",
                "--insecure",
                "--wait-secs",
                "600",
            ],
            env=virtctl_env,
        )
        upload_completed = upload.returncode == 0

        observed_pvc = json.loads(
            kubectl(
                kubeconfig,
                ["get", "pvc", "-n", namespace, claim, "-o", "json"],
            ).stdout
        )
        pvc_phase = observed_pvc["status"].get("phase")
        annotations = observed_pvc["metadata"].get("annotations", {})
        if not (
            observed_pvc["metadata"]["uid"] == pvc_uid
            and observed_pvc["spec"]["storageClassName"]
            == target_config["storage_class"]
            and observed_pvc["spec"]["volumeMode"]
            == target_config["volume_mode"]
            and annotations.get("ok-linux.openkubes.io/image-sha256")
            == image_digest
            and annotations.get(
                "ok-linux.openkubes.io/composition-digest"
            )
            == boundary["source"]["composition_digest"]
            and annotations.get("cdi.kubevirt.io/storage.pod.phase")
            == "Succeeded"
            and pvc_phase == "Bound"
        ):
            raise ValueError("created PVC did not reach the exact uploaded state")
        checks.append(
            {
                "check": "new PVC is Bound with CDI upload Succeeded",
                "status": "PASS",
            }
        )

        write_result(
            status="PASS",
            started_at=started_at,
            source_commit=source_commit,
            image_digest=image_digest,
            target=target,
            checks=checks,
            namespace_created=namespace_created,
            pvc_created=pvc_created,
            upload_completed=upload_completed,
            namespace_uid=namespace_uid,
            pvc_uid=pvc_uid,
            pvc_phase=pvc_phase,
        )
        print(
            f"PASS published {image_digest} to "
            f"{namespace}/{claim} without overwrite or delete"
        )
        print(f"Evidence: {RESULT_PATH}")
        return 0
    except (
        json.JSONDecodeError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as error:
        checks.append(
            {
                "check": "publisher execution",
                "status": "FAIL",
            }
        )
        write_result(
            status="FAIL",
            started_at=started_at,
            source_commit=source_commit,
            image_digest=image_digest,
            target=target,
            checks=checks,
            namespace_created=namespace_created,
            pvc_created=pvc_created,
            upload_completed=upload_completed,
            namespace_uid=namespace_uid,
            pvc_uid=pvc_uid,
            pvc_phase=pvc_phase,
            error=str(error),
        )
        print(f"FAIL {error}", file=sys.stderr)
        if namespace_created or pvc_created:
            print(
                "No automatic cleanup was attempted; inspect the exact "
                "OK-125 resources before any recovery.",
                file=sys.stderr,
            )
        return 1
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


if __name__ == "__main__":
    raise SystemExit(main())
