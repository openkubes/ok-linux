# ok-linux profile: flatcar-kubevirt

This is the constrained production profile accepted by
[ADR-009](../../docs/adr/ADR-009-flatcar-kubevirt-constrained-support.md).
It is an optional implementation of the unchanged ADR-Platform-016 OS
Capability Contract. Talos remains the default OpenKubes host OS.

## Exact support envelope

| Dimension | Value |
|---|---|
| Flatcar | stable 4593.2.4 |
| Architecture | amd64 only |
| Provider | KubeVirt only |
| Kubernetes | v1.34.1 only |
| CAPI / CABPK / KCP | v1.13.3 |
| CAPK | v0.11.2 |
| KubeVirt | v1.8.1 |
| Cilium | 1.19.6 |
| Clone target | `ok-storage-block` / Longhorn, RWO filesystem, 50 GiB |
| Required KubeVirt feature gate | `ExpandDisks` |
| Runtime-validated topology | one control-plane and one worker |

The optional `gpu-single-replica` demo profile is not a production support
claim. It keeps the shared Golden Image on `ok-storage-block`, schedules the
KubeVirt VMs on `ok-gpu`, and places disposable 20 GiB control-plane and
30 GiB worker clone volumes on the explicit one-replica
`ok-storage-block-gpu-test` class. It must be selected
explicitly and provides no storage high availability.

`ok-cluster` must reject any attempted override outside this envelope. This
profile owns the supported provider storage requirements; `ok-cluster` owns
their KubeVirt/CDI implementation, scheduling, and CAPI lifecycle mechanics.
The shared Golden Image remains unchanged and immutable. Profile revision 5
binds newly rendered MachineTemplates and boot-volume names to the Longhorn
clone-target contract and its 50 GiB boot capacity. Revisions 2 and 3 remain
reserved by the historical OK-125 replacement evidence; revision 4 records
the initial 20 GiB Longhorn clone contract.

## Lifecycle

- Bootstrap uses CABPK Ignition transported by a Secret-backed CAPK
  ConfigDrive.
- OS/profile changes use immutable, identity-bound node replacement.
- Failed replacement recovery reverts declared template references and lets
  controllers reconcile.
- SSH, remote shell, package-manager maintenance, and imperative guest mutation
  are not supported lifecycle authorities.
- The Flatcar in-guest updater is not the OpenKubes cluster lifecycle
  authority.

## Upgrades and expansion

Any version, architecture, provider, topology, image, bootstrap, CNI, or
management-storage change invalidates this profile until the affected OK-125
gates are reproduced. ARM64 artifact verification does not grant ARM64 runtime
support.
