#!/usr/bin/env python3
"""Build a byte-reproducible Flatcar/Kubernetes KubeVirt golden image.

The verified Flatcar image remains the immutable backing input. Kubernetes
binaries are injected into the writable ROOT partition under /opt/bin without
modifying Flatcar's signed A/B USR partitions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
ADOPTION = ROOT / "docs" / "adoption" / "OK-125"
ARTIFACT_MANIFEST_PATH = ADOPTION / "artifact-manifest.yaml"
ARTIFACT_EVIDENCE_PATH = ADOPTION / ".evidence" / "artifacts-amd64.json"
TOOLS_DIR = ADOPTION / ".tools"
OUTPUT_DIR = TOOLS_DIR / "golden-amd64"
OUTPUT_IMAGE = OUTPUT_DIR / "flatcar-4593.2.4-kubernetes-v1.34.1-amd64.qcow2"
RESULT_PATH = ADOPTION / ".evidence" / "golden-image-amd64.json"
NBD_DEVICE = Path("/dev/nbd0")
FIXED_TIME = "2026-07-07 19:53:54"
FIXED_TIME_HEX = "0x6a4d5952"
ROOT_INODE_TIME_HEX = "0x6a4d5256"
ROOT_CRTIME_HEX = "0x6a4d4f9e"
EXPECTED_QEMU_VERSION = "qemu-img version 8.2.2"
EXPECTED_DEBUGFS_VERSION = "debugfs 1.47.0"
EXPECTED_FAKETIME_VERSION = "0.9.10"


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def progress(message: str) -> None:
    print(f"BUILD {message}", flush=True)


def run(
    command: list[str],
    *,
    capture: bool = True,
    env: dict[str, str] | None = None,
) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=capture,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        output = ""
        if capture:
            output = (result.stdout + result.stderr).strip()
        raise ValueError(f"{' '.join(command[:2])} failed: {output}")
    return result.stdout if capture else ""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def git_state() -> tuple[str, bool]:
    safe = f"safe.directory={ROOT}"
    commit = run(["git", "-c", safe, "rev-parse", "HEAD"]).strip()
    tracked = subprocess.run(
        ["git", "-c", safe, "diff", "--quiet"],
        cwd=ROOT,
        check=False,
    )
    staged = subprocess.run(
        ["git", "-c", safe, "diff", "--cached", "--quiet"],
        cwd=ROOT,
        check=False,
    )
    required_inputs_tracked = subprocess.run(
        [
            "git",
            "-c",
            safe,
            "ls-files",
            "--error-unmatch",
            str(ARTIFACT_MANIFEST_PATH.relative_to(ROOT)),
            str(Path(__file__).resolve().relative_to(ROOT)),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    clean = (
        tracked.returncode == 0
        and staged.returncode == 0
        and required_inputs_tracked.returncode == 0
    )
    return commit, clean


def tool_versions() -> dict[str, str]:
    qemu = run(["qemu-img", "--version"]).splitlines()[0]
    debugfs_result = subprocess.run(
        ["debugfs", "-V"], capture_output=True, text=True, check=False
    )
    debugfs = (debugfs_result.stdout + debugfs_result.stderr).splitlines()[0]
    faketime = run(["faketime", "--version"]).strip()
    if not qemu.startswith(EXPECTED_QEMU_VERSION):
        raise ValueError(f"unexpected qemu-img version: {qemu}")
    if not debugfs.startswith(EXPECTED_DEBUGFS_VERSION):
        raise ValueError(f"unexpected debugfs version: {debugfs}")
    if EXPECTED_FAKETIME_VERSION not in faketime:
        raise ValueError(f"unexpected faketime version: {faketime}")
    return {
        "qemu_img": qemu,
        "debugfs": debugfs,
        "faketime": faketime,
    }


def composition(manifest: dict) -> dict:
    flatcar = manifest["flatcar"]
    kubernetes = manifest["kubernetes"]
    flatcar_amd64 = flatcar["architectures"]["amd64"]
    kubernetes_amd64 = kubernetes["architectures"]["amd64"]
    return {
        "schema_version": 1,
        "kind": "OpenKubesGoldenImageComposition",
        "architecture": "amd64",
        "install_root": "/opt/bin",
        "flatcar": {
            "channel": flatcar["channel"],
            "version": str(flatcar["version"]),
            "base_boot_image_digest": (
                f"sha256:{flatcar_amd64['boot_image']['sha256']}"
            ),
        },
        "kubernetes": {
            "version": kubernetes["version"],
            "bundle_digest": kubernetes_amd64["bundle_digest"],
            "binaries": {
                name: f"sha256:{digest}"
                for name, digest in sorted(
                    kubernetes_amd64["binaries"].items()
                )
            },
        },
    }


def artifact_inputs(manifest: dict) -> tuple[Path, dict[str, Path]]:
    flatcar = manifest["flatcar"]["architectures"]["amd64"]
    kubernetes = manifest["kubernetes"]["architectures"]["amd64"]
    cache = TOOLS_DIR / "artifacts-amd64"
    base = cache / flatcar["boot_image"]["file"]
    binaries = {name: cache / name for name in sorted(kubernetes["binaries"])}
    if not base.is_file() or sha256(base) != flatcar["boot_image"]["sha256"]:
        raise ValueError("verified Flatcar amd64 base image is missing or changed")
    for name, path in binaries.items():
        if not path.is_file() or sha256(path) != kubernetes["binaries"][name]:
            raise ValueError(f"verified Kubernetes {name} is missing or changed")
    return base, binaries


def root_partition(device: Path) -> Path:
    return Path(f"{device}p9")


def nbd_pid_path(device: Path) -> Path:
    return Path("/sys/class/block") / device.name / "pid"


def wait_for_partition(device: Path) -> Path:
    partition = root_partition(device)
    for _ in range(100):
        if partition.exists():
            return partition
        time.sleep(0.1)
    raise ValueError(f"partition did not appear: {partition}")


def connect(
    image: Path, device: Path, *, read_only: bool = False
) -> Path:
    if nbd_pid_path(device).exists():
        raise ValueError(f"{device} is already in use")
    command = ["qemu-nbd"]
    if read_only:
        command.append("--read-only")
    command.extend([f"--connect={device}", str(image)])
    run(command)
    return wait_for_partition(device)


def disconnect(device: Path) -> None:
    if nbd_pid_path(device).exists():
        run(["qemu-nbd", "--disconnect", str(device)])


def inode_normalization(path: str, mode: str) -> list[str]:
    commands = [
        f"set_inode_field {path} mode {mode}",
        f"set_inode_field {path} uid 0",
        f"set_inode_field {path} gid 0",
    ]
    for field in ("atime", "ctime", "mtime", "crtime"):
        commands.extend(
            [
                f"set_inode_field {path} {field} {FIXED_TIME_HEX}",
                f"set_inode_field {path} {field}_extra 0",
            ]
        )
    return commands


def debugfs_commands(
    binaries: dict[str, Path], composition_path: Path
) -> list[str]:
    commands = [
        "mkdir /opt",
        "mkdir /opt/bin",
        "mkdir /opt/openkubes",
    ]
    for name, path in binaries.items():
        commands.append(f"write {path} /opt/bin/{name}")
    commands.append(
        f"write {composition_path} /opt/openkubes/golden-image.json"
    )
    for name in binaries:
        commands.extend(inode_normalization(f"/opt/bin/{name}", "0100755"))
    commands.extend(
        inode_normalization(
            "/opt/openkubes/golden-image.json",
            "0100644",
        )
    )
    for directory in ("/opt/bin", "/opt/openkubes", "/opt"):
        commands.extend(inode_normalization(directory, "040755"))

    # Creating /opt changes the root directory timestamps. Restore the exact
    # signed-base values, including nanosecond fields.
    commands.extend(
        [
            f"set_inode_field / atime {ROOT_INODE_TIME_HEX}",
            "set_inode_field / atime_extra 0x73443a5c",
            f"set_inode_field / ctime {ROOT_INODE_TIME_HEX}",
            "set_inode_field / ctime_extra 0x846ebe90",
            f"set_inode_field / mtime {ROOT_INODE_TIME_HEX}",
            "set_inode_field / mtime_extra 0x846ebe90",
            f"set_inode_field / crtime {ROOT_CRTIME_HEX}",
            "set_inode_field / crtime_extra 0",
            f"set_super_value mtime {FIXED_TIME_HEX}",
            f"set_super_value lastcheck {FIXED_TIME_HEX}",
            "set_super_value mnt_count 1",
            "set_super_value kbytes_written 0",
        ]
    )
    return commands


def build_once(
    *,
    base: Path,
    binaries: dict[str, Path],
    composition_path: Path,
    destination: Path,
    temporary: Path,
    nbd_device: Path,
    build_name: str,
) -> None:
    progress(f"assemble {destination.name}")
    overlay = temporary / f"{destination.stem}.overlay.qcow2"
    command_file = temporary / f"{destination.stem}.debugfs"
    command_file.write_text(
        "\n".join(debugfs_commands(binaries, composition_path)) + "\n",
        encoding="utf-8",
    )
    run(
        [
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            str(base),
            str(overlay),
        ]
    )
    try:
        partition = connect(overlay, nbd_device)
        progress(f"inject verified binaries into {destination.name}")
        fake_environment = {**os.environ, "TZ": "UTC"}
        run(
            [
                "faketime",
                "-f",
                FIXED_TIME,
                "debugfs",
                "-w",
                "-f",
                str(command_file),
                str(partition),
            ],
            env=fake_environment,
        )
        verify_partition_contents(
            partition,
            binaries,
            composition_path.read_bytes(),
            temporary,
            f"injected-{build_name}",
        )
        run(["e2fsck", "-fn", str(partition)])
    finally:
        disconnect(nbd_device)

    progress(f"flatten {destination.name}")
    run(
        [
            "qemu-img",
            "convert",
            "-f",
            "qcow2",
            "-O",
            "qcow2",
            "-o",
            "compat=0.10,cluster_size=65536",
            str(overlay),
            str(destination),
        ]
    )
    run(["qemu-img", "check", str(destination)])


def verify_partition_contents(
    partition: Path,
    binaries: dict[str, Path],
    expected_composition: bytes,
    temporary: Path,
    prefix: str,
) -> None:
    for name, source in binaries.items():
        dumped = temporary / f"{prefix}-{name}"
        run(
            [
                "debugfs",
                "-R",
                f"dump /opt/bin/{name} {dumped}",
                str(partition),
            ]
        )
        if sha256(dumped) != sha256(source):
            raise ValueError(f"embedded Kubernetes {name} digest changed")
    dumped_composition = temporary / f"{prefix}-golden-image.json"
    run(
        [
            "debugfs",
            "-R",
            (
                "dump /opt/openkubes/golden-image.json "
                f"{dumped_composition}"
            ),
            str(partition),
        ]
    )
    if dumped_composition.read_bytes() != expected_composition:
        raise ValueError("embedded golden-image composition changed")


def verify_embedded(
    image: Path,
    binaries: dict[str, Path],
    expected_composition: bytes,
    temporary: Path,
    nbd_device: Path,
) -> None:
    progress("verify embedded composition and binary digests")
    try:
        partition = connect(image, nbd_device, read_only=True)
        verify_partition_contents(
            partition,
            binaries,
            expected_composition,
            temporary,
            "verified",
        )
    finally:
        disconnect(nbd_device)


def write_result(
    *,
    status: str,
    started_at: str,
    source_commit: str | None,
    worktree_clean: bool | None,
    toolchain: dict[str, str],
    composition_value: dict,
    composition_digest: str | None = None,
    image_digest: str | None = None,
    error: str | None = None,
) -> None:
    payload: dict[str, object] = {
        "schema_version": 1,
        "suite": "OK-125-golden-image",
        "status": status,
        "scope": "deterministic-amd64-build-not-runtime-adoption",
        "started_at": started_at,
        "completed_at": now(),
        "source_commit": source_commit,
        "worktree_clean": worktree_clean,
        "architecture": "amd64",
        "provider": "kubevirt",
        "reproduction_runs": 2,
        "toolchain": toolchain,
        "composition": composition_value,
        "composition_digest": composition_digest,
        "image": {
            "file": OUTPUT_IMAGE.name,
            "sha256": image_digest,
            "embedded_path": "/opt/bin",
        },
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
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--nbd-device",
        default="/dev/nbd0",
        help="reserved NBD device; only /dev/nbd0 is accepted in this spike",
    )
    args = parser.parse_args()
    if args.nbd_device != str(NBD_DEVICE):
        raise SystemExit("ERROR: OK-125 builder accepts only /dev/nbd0")
    if platform.system() != "Linux":
        raise SystemExit("ERROR: OK-125 golden image build requires Linux")
    if os.geteuid() != 0:
        raise SystemExit("ERROR: run the OK-125 golden image builder as root")

    started_at = now()
    source_commit: str | None = None
    clean: bool | None = None
    tools: dict[str, str] = {}
    composition_value: dict = {}
    try:
        progress("validate source state and artifact evidence")
        source_commit, clean = git_state()
        if not clean and os.environ.get("OK125_ALLOW_DIRTY") != "1":
            raise ValueError("golden image build requires a clean worktree")
        artifact_evidence = json.loads(
            ARTIFACT_EVIDENCE_PATH.read_text(encoding="utf-8")
        )
        if (
            artifact_evidence.get("status") != "PASS"
            or artifact_evidence.get("architecture") != "amd64"
            or artifact_evidence.get("source_commit") != source_commit
            or artifact_evidence.get("worktree_clean") is not True
        ):
            raise ValueError(
                "clean amd64 artifact evidence for the current commit is required"
            )
        tools = tool_versions()
        manifest = load_yaml(ARTIFACT_MANIFEST_PATH)
        composition_value = composition(manifest)
        composition_bytes = (
            json.dumps(
                composition_value,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
        composition_digest = "sha256:" + hashlib.sha256(
            composition_bytes
        ).hexdigest()
        base, binaries = artifact_inputs(manifest)
        progress("verified build inputs and pinned toolchain")
        run(["modprobe", "nbd", "max_part=16"])
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="ok125-golden-") as temp:
            temporary = Path(temp)
            composition_path = temporary / "golden-image.json"
            composition_path.write_bytes(composition_bytes)
            first = temporary / "golden-a.qcow2"
            second = temporary / "golden-b.qcow2"
            build_once(
                base=base,
                binaries=binaries,
                composition_path=composition_path,
                destination=first,
                temporary=temporary,
                nbd_device=Path("/dev/nbd0"),
                build_name="a",
            )
            build_once(
                base=base,
                binaries=binaries,
                composition_path=composition_path,
                destination=second,
                temporary=temporary,
                nbd_device=Path("/dev/nbd1"),
                build_name="b",
            )
            first_digest = sha256(first)
            second_digest = sha256(second)
            progress("compare two complete qcow2 digests")
            if first_digest != second_digest:
                diagnostic_a = OUTPUT_DIR / "repro-mismatch-a.qcow2"
                diagnostic_b = OUTPUT_DIR / "repro-mismatch-b.qcow2"
                shutil.copyfile(first, diagnostic_a)
                shutil.copyfile(second, diagnostic_b)
                logical_compare = subprocess.run(
                    [
                        "qemu-img",
                        "compare",
                        "-s",
                        str(first),
                        str(second),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                raise ValueError(
                    "two identical golden-image builds produced different "
                    f"digests; logical_compare_rc={logical_compare.returncode}; "
                    f"diagnostics={diagnostic_a},{diagnostic_b}"
                )
            verify_embedded(
                first,
                binaries,
                composition_bytes,
                temporary,
                Path("/dev/nbd2"),
            )
            temporary_output = OUTPUT_IMAGE.with_suffix(".qcow2.part")
            shutil.copyfile(first, temporary_output)
            temporary_output.replace(OUTPUT_IMAGE)

        image_digest = f"sha256:{first_digest}"
        write_result(
            status="PASS",
            started_at=started_at,
            source_commit=source_commit,
            worktree_clean=clean,
            toolchain=tools,
            composition_value=composition_value,
            composition_digest=composition_digest,
            image_digest=image_digest,
        )
        print(f"PASS reproducible golden image {image_digest}")
        print(f"IMAGE {OUTPUT_IMAGE}")
        print(f"EVIDENCE {RESULT_PATH}")
        return 0
    except (
        json.JSONDecodeError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        yaml.YAMLError,
    ) as error:
        write_result(
            status="FAIL",
            started_at=started_at,
            source_commit=source_commit,
            worktree_clean=clean,
            toolchain=tools,
            composition_value=composition_value,
            error=str(error),
        )
        print(f"FAIL {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
