# OK-97 KubeVirt runtime acceptance record

**Date:** 2026-07-28
**Result:** PASS
**Scope:** Flatcar first boot through KubeVirt ConfigDrive without guest networking
or SSH lifecycle authority

## Inputs

| Input | Value |
|---|---|
| Cluster | bare-metal infrastructure cluster (`ok-infra.yaml`) |
| Kubernetes | RKE2 `v1.35.5+rke2r1` |
| KubeVirt | `v1.8.1`, phase `Deployed` |
| CDI | `v1.65.0`, phase `Deployed` |
| Flatcar channel/version | stable / `4593.2.4` |
| Provider artifact | `flatcar_production_kubevirt_image.qcow2` |
| Image SHA-256 | `6ed6c46d843c8d2a56b2213edf6888e8a65984a92bd06f15e2cec0880a834704` |
| Signing-key primary fingerprint | `F88CFEDEFF29A5B4D9523864E25D9AED0593B34A` |
| Signing subkey used by artifact | `52F145DFD00BBDCD928CBB5A32DA80F91EF52974` |
| Butane | `v0.28.0`, checksum-verified |
| Butane config | `fixtures/runtime-smoke.bu` |
| Rendered Ignition SHA-256 | `99ce84233dab617ef0e5c398b014b08ceecd255fd9e3a0957d29280350db334d` |
| Rendered VM SHA-256 | `c7cccc047f3edf970992a2ea4f4fb43ab6e266bc024fa27eeeb280d6fe56d754` |
| Storage | `ok-storage-block`, 15 GiB RWO filesystem PVC |
| Runtime node | `ok-gpu`, KVM |

The Flatcar public key fingerprint was checked before import. GPG reported a good
signature from `Flatcar Buildbot (Official Builds)` for the pinned provider image.

## Provider boundary discovered

The first diagnostic attempt used the generic
`flatcar_production_qemu_image.img`. It booted, but its
`flatcar.oem.id=qemu` profile did not consume KubeVirt ConfigDrive as Ignition.
That artifact was rejected for KubeVirt evidence and its VM/PVC were deleted.

The successful run used the distinct Flatcar KubeVirt OEM artifact. It booted with
`flatcar.oem.id=kubevirt`, consumed `cloudInitConfigDrive`, applied Ignition,
performed the kernel-argument reboot, ran the declarative evidence unit, and
powered itself off. This is Flatcar-specific provider profile semantics; the
shared ADR-016 contract was not changed.

## Procedure and enforced boundaries

1. Verify KubeVirt/CDI health and server-side dry-run the stopped VM manifest.
2. Download and signature-check the pinned KubeVirt OEM image with
   `make ok97-kubevirt-tools`.
3. Upload the local verified image through a localhost CDI port-forward into an
   isolated platform-owned PVC. The VM contains no public image URL.
4. Create the VM with `runStrategy: Manual`,
   `autoattachPodInterface: false`, no interfaces/networks, and no SSH key or
   password.
5. Start once, collect the serial log from KubeVirt, and require VMI phase
   `Succeeded`.
6. Change only the spike PVs from the cluster's `Retain` policy to `Delete`,
   remove the namespace, and verify namespace, PVs, and Longhorn volumes are gone.

The lifecycle under test did not use SSH, package-manager mutation, guest login,
or Guest Agent mutation. A read-only Guest Agent query was used during diagnosis
of the rejected QEMU-OEM attempt; it was not a provisioning or recovery authority.

## Captured evidence

Selected serial evidence:

```text
flatcar.oem.id=kubevirt
Ignition finished successfully
OK97_RUNTIME_BEGIN
VERSION_ID=4593.2.4
ticket=OK-97
profile=flatcar-contract-runtime-smoke
authority=ignition
ssh_mutation=false
vda3  USR-A
vda4  USR-B
OK97_RUNTIME_PASS
```

Final orchestration state:

```text
VirtualMachine          Stopped
VirtualMachineInstance  Succeeded
pod interface           absent from VM/VMI spec
namespace               deleted
spike PVs               deleted
spike Longhorn volumes  deleted
ok-gpu                   Ready
ok-infra                 Ready
```

## Acceptance statement

This run closes the KubeVirt runtime portion of E3 and E6 for amd64:

- a provider-specific signed image was placed in platform-owned storage;
- the same provider-neutral Ignition bytes used by QEMU were delivered through
  KubeVirt profile semantics;
- first boot, reboot, serial evidence, and shutdown completed without SSH or a
  guest network;
- the A/B layout remained visible;
- cleanup left no spike namespace, PV, or Longhorn volume.

It does not close Kubernetes Node Ready, actual passive-partition update,
forced-failure rollback, Day-2 replacement convergence, provider-scoped secret
injection, or representative ARM64 gates.
