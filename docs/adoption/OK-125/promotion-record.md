# OK-125 constrained lifecycle promotion record

**Date:** 2026-07-30

**Decision:** `CONSTRAINED_ACCEPTED`

**Deployment:** `ENABLED_CONSTRAINED`

## Promotion

The ordinary `ok-cluster` lifecycle may consume
`profiles/flatcar-kubevirt/profile.yaml` only through the fail-closed Flatcar
profile resolver. The resolver materializes the exact ADR-009 amd64/KubeVirt
envelope and rejects attempts to override:

- architecture, provider, Flatcar or Kubernetes version;
- canonical OS/image identity or golden-image source;
- bootstrap format or lifecycle authority;
- the one-control-plane/one-worker validated topology; or
- the validated KubeVirt scheduling and target-storage profile.

The promoted profile is `deployable: true`. The historical adoption candidate
remains a non-deployable evidence object, so candidate evidence cannot itself be
applied as a production profile.

## Activation boundary

Promotion adds an ordinary, explicit `TYPE=flatcar` scaffold/render path and a
guarded Flatcar install entry point. Installation requires:

- an explicit management kubeconfig;
- an explicit, locally available Cilium 1.19.6 chart with the validated digest;
- clean, pushed `ok-linux` and `ok-cluster` source states;
- the exact CAPI/CABPK/KCP 1.13.3, CAPK 0.11.2, and KubeVirt 1.8.1
  management envelope plus the CABPK/KCP Ignition feature gates;
- the exact bound golden-image PVC and an unused endpoint; and
- explicit mutation confirmation.

The promotion does not mutate a live cluster. A later installation remains an
operator-initiated action.

## Preserved boundaries

- ADR-Platform-016 is unchanged.
- Talos profile inputs and lifecycle behavior are unchanged.
- Shared renderer semantics do not own Flatcar defaults.
- KubeVirt transport/storage/scheduling mechanics remain in `ok-cluster`.
- No SSH, guest login, remote shell, package-manager operation, inline Secret,
  or imperative guest mutation is introduced.
