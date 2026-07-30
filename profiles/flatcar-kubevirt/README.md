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
| Runtime-validated topology | one control-plane and one worker |

`ok-cluster` must reject any attempted override outside this envelope. Provider
transport, target storage, scheduling, and CAPI lifecycle mechanics remain
owned by `ok-cluster`; this profile owns OS identity, verified artifacts,
bootstrap semantics, and replacement-only lifecycle policy.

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
