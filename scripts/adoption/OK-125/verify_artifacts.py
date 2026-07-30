#!/usr/bin/env python3
"""Verify architecture-specific Flatcar and Kubernetes adoption inputs."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
MANIFEST_PATH = ADOPTION / "artifact-manifest.yaml"
EVIDENCE_DIR = ADOPTION / ".evidence"
TOOLS_DIR = ADOPTION / ".tools"
RESULTS: list[dict[str, str]] = []


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def check(condition: bool, message: str) -> None:
    status = "PASS" if condition else "FAIL"
    RESULTS.append({"check": message, "status": status})
    print(f"{status} {message}", file=sys.stdout if condition else sys.stderr)
    if not condition:
        raise ValueError(message)


def run(command: list[str], *, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()
        raise ValueError(f"{' '.join(command[:2])} failed: {detail}")
    return result.stdout


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path) -> None:
    if destination.is_file():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    print(f"FETCH {url}")
    try:
        with urllib.request.urlopen(url) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def seed(destination: Path, sources: list[Path]) -> None:
    if destination.is_file():
        return
    for source in sources:
        if source.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            return


def cosign_path(manifest: dict) -> Path:
    explicit = os.environ.get("COSIGN_BIN")
    if explicit:
        return Path(explicit).resolve()
    system = platform.system().lower()
    machine = platform.machine().lower()
    machines = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }
    if system not in {"darwin", "linux"} or machine not in machines:
        raise ValueError(f"unsupported cosign host platform: {system}/{machine}")
    host = f"{system}-{machines[machine]}"
    path = TOOLS_DIR / f"cosign-{manifest['tooling']['cosign']['version']}-{host}"
    expected = manifest["tooling"]["cosign"]["host_binaries"][host]
    check(path.is_file() and sha256(path) == expected, "cosign binary is pinned")
    return path


def git_state() -> tuple[str, bool]:
    commit = run(["git", "rev-parse", "HEAD"]).strip()
    clean = not run(["git", "status", "--porcelain"]).strip()
    return commit, clean


def update_verifier():
    path = ROOT / "scripts" / "adoption" / "OK-125" / "verify_update_payload.py"
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("ok125_update_payload", path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load update payload verifier")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verify


def verify_flatcar(manifest: dict, arch: str, cache: Path) -> dict:
    flatcar = manifest["flatcar"]
    version = str(flatcar["version"])
    board = flatcar["architectures"][arch]["board"]
    artifacts = flatcar["architectures"][arch]
    release_url = f"https://stable.release.flatcar-linux.net/{board}/{version}"
    update_url = f"https://update.release.flatcar-linux.net/{board}/{version}"

    key_config = flatcar["image_signing"]
    key = cache / key_config["cache_file"]
    seed(
        key,
        [
            ROOT
            / "docs/spikes/OK-97/.tools"
            / f"flatcar-{version}-amd64"
            / key.name,
            TOOLS_DIR / "discovery-arm64" / key.name,
        ],
    )
    download(key_config["key_source"], key)
    fingerprint_output = run(
        ["gpg", "--batch", "--show-keys", "--with-colons", str(key)]
    )
    fingerprints = [
        line.split(":")[9]
        for line in fingerprint_output.splitlines()
        if line.startswith("fpr:")
    ]
    check(
        bool(fingerprints)
        and fingerprints[0] == key_config["primary_fingerprint"],
        "Flatcar image signing key fingerprint is pinned",
    )

    boot = cache / artifacts["boot_image"]["file"]
    boot_signature = cache / f"{boot.name}.sig"
    if arch == "amd64":
        spike_image = (
            ROOT
            / "docs/spikes/OK-97/.tools"
            / f"flatcar-{version}-amd64"
            / boot.name
        )
        seed(boot, [spike_image])
        seed(boot_signature, [Path(f"{spike_image}.sig")])
    else:
        seed(boot, [TOOLS_DIR / "discovery-arm64" / boot.name])
        seed(boot_signature, [TOOLS_DIR / "discovery-arm64" / boot_signature.name])
    download(f"{release_url}/{boot.name}", boot)
    download(f"{release_url}/{boot_signature.name}", boot_signature)

    with tempfile.TemporaryDirectory(prefix="ok125-gnupg-") as gnupg:
        os.chmod(gnupg, 0o700)
        environment = {**os.environ, "GNUPGHOME": gnupg}
        run(["gpg", "--batch", "--import", str(key)], env=environment)
        run(
            ["gpg", "--batch", "--verify", str(boot_signature), str(boot)],
            env=environment,
        )
    boot_digest = sha256(boot)
    check(
        boot_digest == artifacts["boot_image"]["sha256"],
        "Flatcar KubeVirt image signature and digest verify",
    )

    update_key = ROOT / flatcar["update_signing"]["key_file"]
    check(
        update_key.is_file()
        and sha256(update_key) == flatcar["update_signing"]["key_sha256"],
        "Flatcar update payload key matches signed-image provenance",
    )
    verify_payload = update_verifier()
    verified_payloads: dict[str, dict[str, str | int]] = {}
    amd64_spike = (
        ROOT
        / "docs/spikes/OK-97/.tools"
        / f"flatcar-update-4593.2.3-to-{version}-amd64"
    )
    for name in ("update_payload", "oem_payload"):
        config = artifacts[name]
        payload = cache / config["file"]
        if arch == "amd64":
            old_name = (
                f"flatcar_production_update-{version}.gz"
                if name == "update_payload"
                else f"oem-kubevirt-{version}.gz"
            )
            seed(payload, [amd64_spike / old_name])
        else:
            seed(payload, [TOOLS_DIR / "discovery-arm64" / payload.name])
        download(f"{update_url}/{payload.name}", payload)
        digest, signed_size = verify_payload(payload, update_key)
        check(
            digest == config["sha256"],
            f"Flatcar {name.replace('_', ' ')} signature and digest verify",
        )
        verified_payloads[name] = {
            "sha256": f"sha256:{digest}",
            "signed_bytes": signed_size,
            "verification": config["verification"],
        }

    return {
        "version": version,
        "board": board,
        "boot_image": {
            "sha256": f"sha256:{boot_digest}",
            "verification": artifacts["boot_image"]["verification"],
        },
        **verified_payloads,
    }


def verify_kubernetes(
    manifest: dict, arch: str, cache: Path, cosign: Path
) -> dict:
    kubernetes = manifest["kubernetes"]
    version = kubernetes["version"]
    architecture = kubernetes["architectures"][arch]
    base_url = f"https://dl.k8s.io/release/{version}/bin/linux/{arch}"
    signing = kubernetes["signing"]
    observed: dict[str, str] = {}

    for name, expected in architecture["binaries"].items():
        binary = cache / name
        checksum = cache / f"{name}.sha256"
        signature = cache / f"{name}.sig"
        certificate = cache / f"{name}.cert"
        for suffix, destination in (
            ("", binary),
            (".sha256", checksum),
            (".sig", signature),
            (".cert", certificate),
        ):
            download(f"{base_url}/{name}{suffix}", destination)

        published_checksum = checksum.read_text(encoding="utf-8").strip().split()[0]
        check(
            published_checksum == expected and sha256(binary) == expected,
            f"Kubernetes {name} published and pinned digests match",
        )
        run(
            [
                str(cosign),
                "verify-blob",
                "--certificate",
                str(certificate),
                "--signature",
                str(signature),
                "--certificate-identity",
                signing["certificate_identity"],
                "--certificate-oidc-issuer",
                signing["certificate_oidc_issuer"],
                str(binary),
            ]
        )
        check(True, f"Kubernetes {name} keyless signature verifies")
        observed[name] = expected

    bundle_input = {
        "version": version,
        "architecture": arch,
        "binaries": observed,
    }
    bundle_digest = "sha256:" + hashlib.sha256(
        json.dumps(bundle_input, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    check(
        bundle_digest == architecture["bundle_digest"],
        "Kubernetes bundle identity matches canonical verified inputs",
    )
    return {
        "version": version,
        "distribution": kubernetes["distribution"],
        "bundle_digest": bundle_digest,
        "binaries": {name: f"sha256:{digest}" for name, digest in observed.items()},
        "verification": signing["verification"],
    }


def write_evidence(
    *,
    arch: str,
    started_at: str,
    commit: str | None,
    clean: bool | None,
    artifacts: dict[str, object],
    error: str | None = None,
) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    status = (
        "PASS"
        if RESULTS
        and all(result["status"] == "PASS" for result in RESULTS)
        and error is None
        else "FAIL"
    )
    payload: dict[str, object] = {
        "schema_version": 1,
        "suite": "OK-125-artifacts",
        "status": status,
        "scope": "architecture-specific-input-authenticity-not-runtime-adoption",
        "started_at": started_at,
        "completed_at": now(),
        "architecture": arch,
        "provider": "kubevirt",
        "source_commit": commit,
        "worktree_clean": clean,
        "checks": RESULTS,
        "artifacts": artifacts,
        "runtime_gates": {
            "G1_kubernetes_node_ready": "NOT_TESTED",
            "G2_day2_node_replacement": "NOT_TESTED",
            "G3_provider_scoped_bootstrap_secret": "NOT_TESTED",
            "G4_arm64_boot_update_rollback": "NOT_TESTED",
            "G5_flatcar_kubevirt_support_decision": "NOT_DECIDED",
        },
    }
    if error:
        payload["error"] = error
    destination = EVIDENCE_DIR / f"artifacts-{arch}.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch", choices=("amd64", "arm64"), required=True)
    args = parser.parse_args()
    started_at = now()
    commit: str | None = None
    clean: bool | None = None
    evidence_artifacts: dict[str, object] = {}
    try:
        with MANIFEST_PATH.open(encoding="utf-8") as stream:
            manifest = yaml.safe_load(stream)
        check(
            manifest["metadata"]["status"] == "adoption-input",
            "artifact manifest is an adoption input, not a deployment approval",
        )
        commit, clean = git_state()
        check(
            clean or os.environ.get("OK125_ALLOW_DIRTY") == "1",
            "worktree is clean or dirty execution is explicitly allowed",
        )
        cosign = cosign_path(manifest)
        cache = TOOLS_DIR / f"artifacts-{args.arch}"
        cache.mkdir(parents=True, exist_ok=True)
        evidence_artifacts["flatcar"] = verify_flatcar(manifest, args.arch, cache)
        evidence_artifacts["kubernetes"] = verify_kubernetes(
            manifest, args.arch, cache, cosign
        )
        write_evidence(
            arch=args.arch,
            started_at=started_at,
            commit=commit,
            clean=clean,
            artifacts=evidence_artifacts,
        )
        print(f"Evidence: {EVIDENCE_DIR / f'artifacts-{args.arch}.json'}")
        return 0
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as error:
        if not any(result["status"] == "FAIL" for result in RESULTS):
            RESULTS.append(
                {
                    "check": "artifact validator execution",
                    "status": "FAIL",
                    "detail": str(error),
                }
            )
        write_evidence(
            arch=args.arch,
            started_at=started_at,
            commit=commit,
            clean=clean,
            artifacts=evidence_artifacts,
            error=str(error),
        )
        print(f"FAIL {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
