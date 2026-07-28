# OK-97 QEMU runtime acceptance record

**Date:** 2026-07-28
**Result:** PASS
**Scope:** provider-neutral Flatcar first boot through Ignition without SSH

## Inputs

| Input | Value |
|---|---|
| Flatcar channel/version | stable / `4593.2.4` |
| Artifact | `flatcar_production_qemu_image.img` (QCOW2) |
| Image SHA-256 | `84100f7e9618fc7ab28dc08c168fd6d355e48d205a4e78ba744efc93c2a772e0` |
| Signing-key primary fingerprint | `F88CFEDEFF29A5B4D9523864E25D9AED0593B34A` |
| Signing subkey used by artifact | `52F145DFD00BBDCD928CBB5A32DA80F91EF52974` |
| Butane | `v0.28.0`, checksum-verified |
| Butane config | `fixtures/runtime-smoke.bu` |
| Rendered Ignition SHA-256 | `9b9f2deac1122015b6a5624a0b9e3c9f57d1d2d29b4b42a36f50308523d728d8` |
| Host | Darwin 25.3.0, x86_64 |
| Hypervisor | QEMU 11.0.3, TCG |

The Flatcar public key fingerprint was checked before import. GPG reported a good
signature from `Flatcar Buildbot (Official Builds)` for the pinned image.

## Procedure

```sh
make ok97-runtime-tools
make ok97-runtime-qemu
```

The runtime target:

1. re-verifies the image signature;
2. strictly renders the versioned Butane fixture;
3. boots a fresh QCOW2 copy with Ignition supplied over QEMU `fw_cfg`;
4. configures no NIC, SSH forwarding, authorized key, password, or interactive
   mutation channel;
5. receives evidence from a declaratively installed oneshot service on `ttyS0`;
6. lets the guest power itself off.

The Intel macOS host uses TCG because HVF does not support the Q35/SMM combination
used by the upstream Flatcar launcher. This affects speed, not the guest artifacts
or lifecycle under test.

## Captured evidence

Selected serial evidence:

```text
Ignition finished successfully
OK97_RUNTIME_BEGIN
VERSION_ID=4593.2.4
ticket=OK-97
profile=flatcar-qemu-runtime-smoke
authority=ignition
ssh_mutation=false
vda3  USR-A
vda4  USR-B
OK97_RUNTIME_PASS
```

The machine-readable ignored run record reported:

```json
{
  "schema_version": 1,
  "suite": "OK-97-runtime-qemu",
  "status": "PASS",
  "flatcar_version": "4593.2.4",
  "image_sha256": "84100f7e9618fc7ab28dc08c168fd6d355e48d205a4e78ba744efc93c2a772e0",
  "ignition_sha256": "9b9f2deac1122015b6a5624a0b9e3c9f57d1d2d29b4b42a36f50308523d728d8",
  "ssh_transport_configured": false,
  "evidence_marker": "OK97_RUNTIME_PASS"
}
```

## Acceptance statement

This run demonstrates that the Flatcar profile can:

- provision from versioned, machine-readable desired state;
- boot the pinned and signed OS artifact;
- apply Ignition successfully;
- expose the documented `USR-A`/`USR-B` layout;
- emit evidence and shut down without SSH or another interactive mutation path.

It strengthens E1, E3, E4, and E6. It does not prove that an OS update is
transactional until an update payload and failed-boot rollback are exercised.

## Remaining gates

- KubeVirt boot using the provider overlay
- Declarative Kubernetes bootstrap to Node Ready
- Platform-owned image/PVC and update-payload distribution
- Actual passive-partition update
- Forced failed-boot automatic rollback
- Day-2 node replacement convergence
- Provider-scoped bootstrap secret injection
- Representative ARM64 edge hardware
