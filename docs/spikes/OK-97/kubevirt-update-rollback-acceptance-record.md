# OK-97 KubeVirt update and rollback acceptance record

**Date:** 2026-07-28
**Result:** PASS
**Scope:** Flatcar atomic update and automatic failed-boot rollback on amd64
KubeVirt without guest networking or SSH lifecycle authority

## Inputs

| Input | Value |
|---|---|
| Cluster | bare-metal infrastructure cluster (`ok-infra.yaml`) |
| Kubernetes | RKE2 `v1.35.5+rke2r1` |
| KubeVirt | `v1.8.1`, phase `Deployed` |
| CDI | `v1.65.0`, phase `Deployed` |
| Source | Flatcar stable `4593.2.3` KubeVirt image |
| Source image SHA-256 | `da08f1514fc27158d80fc23fd730a83ef21db951c594c839ccbc9f82768eafe5` |
| Target | Flatcar stable `4593.2.4` offline update payload |
| Update payload SHA-256 | `0237ffb1754a513b3e3d1ceaa8f05812b16ba4790f383dfd58b2ef62d7b53314` |
| Target OEM extension | `oem-kubevirt.gz` |
| OEM extension SHA-256 | `f6161989c74beded01075183b66c0e37013eeb58687b5ec69e7d58208b133d12` |
| Signing-key primary fingerprint | `F88CFEDEFF29A5B4D9523864E25D9AED0593B34A` |
| Butane | `v0.28.0`, checksum-verified |
| Healthy Ignition SHA-256 | `ad6026ccade00236226be2f71139acb9d87c16add6596c31d0bce8fd2fdff36d` |
| Failure Ignition SHA-256 | `711e73fd37ee7f2ed355656a6c529fa358cc54e4eec21f103d0a4f18a79ba286` |
| Payload ISO SHA-256 | `489569dd41a636bd4d40f4d64fe4d1fb587a98ed82013bc1020d33b0aa569892` |
| Storage | `ok-storage-block`, RWO filesystem PVCs |
| Runtime node | `ok-gpu`, KVM |

The pinned public key fingerprint was checked before import. GPG reported good
signatures from `Flatcar Buildbot (Official Builds)` for both source images.
`flatcar-update` and the in-guest update engine accepted the pinned target payload
and KubeVirt OEM extension without a signature-bypass option.

## Provider boundary

The update service and A/B slot semantics are Flatcar profile behavior. KubeVirt
adds only the provider-specific source image, `oem-kubevirt.gz`, ConfigDrive
Ignition transport, PVC attachment, and serial-log collection. Those provider
details do not redefine ADR-Platform-016.

The installed KubeVirt `v1.8.1` API accepts
`cloudInitConfigDrive.secretRef`; its controller requires the referenced Secret
key to be named `userdata`. The Secret contained rendered Ignition, not a
credential. Both VMs had `autoattachPodInterface: false`, no SSH key or password,
and a read-only payload disk with serial `ok97payload`.

## Procedure

```sh
OK97_KUBECONFIG=/Users/arash/.kube/ok-infra.yaml \
  make ok97-runtime-update-kubevirt
```

The harness:

1. verifies the pinned source-image signatures and records all payload digests;
2. strictly renders one versioned Butane fixture for each case, adding only the
   declarative failure marker to the failure case;
3. server-side validates both VM manifests;
4. uploads two fresh source disks and one shared read-only payload ISO to an
   isolated namespace;
5. starts each VM paused, streams the Libvirt serial log from its
   `virt-launcher` pod, then unpauses it;
6. requires the expected serial sequence and VMI phase `Succeeded`;
7. changes only the spike PVs from `Retain` to `Delete`, deletes the namespace,
   and verifies removal of its PVs and Longhorn volumes.

There was no guest login, SSH transport, package-manager mutation, Guest Agent
mutation, public update service, or writable network interface in the lifecycle
under test.

## Healthy update observation

```text
OK97_UPDATE_SOURCE_BEGIN
source_version=4593.2.3
source_active=/dev/vda3
OK97_UPDATE_STAGED
CURRENT_OP=UPDATE_STATUS_UPDATED_NEED_REBOOT
OK97_UPDATE_HEALTHY_TARGET_PENDING
pending_target_version=4593.2.4
pending_target_active=/dev/vda4
OK97_UPDATE_HEALTH_WAIT attempt=40 usr_b=0x2000000000000 successful=0
OK97_UPDATE_HEALTHY_TARGET
target_version=4593.2.4
target_active=/dev/vda4
target_usr_b=0x102000000000000 successful=1
OK97_UPDATE_HEALTHY_PASS
```

The source remained on `USR-A`; staging wrote the passive slot; the first target
boot used `USR-B`; and Flatcar marked the healthy target successful before the
guest powered itself off.

## Forced-failure rollback observation

```text
OK97_UPDATE_SOURCE_BEGIN
source_version=4593.2.3
source_active=/dev/vda3
OK97_UPDATE_STAGED
CURRENT_OP=UPDATE_STATUS_UPDATED_NEED_REBOOT
OK97_UPDATE_FAILURE_TARGET
failure_target_version=4593.2.4
failure_target_active=/dev/vda4
failure_target_usr_b=0x2000000000000 successful=0
OK97_UPDATE_ROLLBACK_SOURCE
rollback_version=4593.2.3
rollback_active=/dev/vda3
OK97_UPDATE_ROLLBACK_PASS
```

The declarative health-gate failure prevented `USR-B` from being marked
successful. After reboot, GRUB selected the intact `USR-A` deployment and the
original version booted without an interactive recovery action.

## Final state

```text
healthy VMI             Succeeded
failure VMI             Succeeded
pod interface           absent from both VM specs
SSH transport           absent
namespace               deleted
spike PVs               deleted
spike Longhorn volumes  deleted
ok-gpu                   Ready
ok-infra                 Ready
```

## Acceptance statement

This run closes the amd64 KubeVirt runtime gate for E4:

- the update was written transactionally to the passive deployment;
- no partially upgraded deployment became the active healthy state;
- the healthy target was marked successful only after boot;
- a deliberately unaccepted target rolled back automatically to the intact
  source deployment;
- all orchestration and evidence collection remained outside an SSH or
  imperative guest-mutation path.

This does not close Kubernetes Node Ready, Day-2 replacement convergence,
provider-scoped bootstrap-secret injection, or representative ARM64
boot/update/rollback gates.
