# OK-125 amd64 KubeVirt runtime acceptance record

**Status:** PASS for G1, G2, and G3; G4 is explicitly out of the amd64-only
support envelope; G5 is constrained-accepted; exact ordinary lifecycle
promotion is enabled by a separate profile

**Completed:** 2026-07-29T17:26:24Z

**Scope:** disposable `ok125-flatcar` cluster on the `ok-infra` management
cluster, one control-plane and one worker, amd64/KubeVirt

## Versioned sources

- `ok-linux`: `5f2dd5d8091774ad7b24475ba58050408e48ad55`
- `ok-cluster` G1/G3 runtime:
  `615feb304d576a0cc05edb2adcc4418ba5527474`
- `ok-cluster` G2 runtime:
  `74267236cb5752bb7e1f521b3a5eab3c95d1e49b`
- every runtime source was clean and present on its origin before mutation

The shared OS contract remained ADR-Platform-016. No Talos input changed.
Flatcar/KubeVirt profile mechanics remained outside the shared contract.

## G1 — Kubernetes bootstrap to Node Ready

**Result:** PASS

- CABPK and KCP `v1.13.3` ran with
  `KubeadmBootstrapFormatIgnition=true`.
- The runtime consumed the published, platform-owned PVC
  `ok-images/flatcar-stable-4593-2-4-amd64-kubevirt`, UID
  `8e2a4094-3ef1-437f-b4e1-b9b2fb511119`, image digest
  `sha256:49b72cf26d27d4747d6252c64582f17fdbd7d629993beebbcf997794333a978a`.
- The deterministic baseline manifest digest was
  `sha256:d2a09d1143a5926f2e8ae0f0cf59f8b7302c6d77198de29640e8afef98cd4bb2`.
- One control-plane Node and one worker reached `Ready=True`, reported
  Flatcar 4593.2.4 and Kubernetes `v1.34.1`, and matched their
  `kubevirt://` Machine ProviderIDs.
- Digest-verified Cilium `1.19.6` reported healthy.

No public runtime artifact fetch, SSH credential, guest login, remote shell,
package-manager operation, or imperative guest mutation was used.

## G3 — provider-scoped bootstrap Secret injection

**Result:** PASS

- Both KubeadmConfigs reached `Ready=True` with `format: ignition`.
- Each generated runtime Secret was owned by its namesake KubeadmConfig and
  contained only the expected key names `format` and `value`.
- Each KubeVirt VM consumed exactly one Secret-backed ConfigDrive reference.
- Evidence contains Secret names, UIDs, key names, owner references, and
  lifecycle state only. It contains no Secret value, bootstrap payload, or
  secret-content digest.
- The scoped `datavolumes/source` clone authorization bound only the
  disposable namespace service account.

## G2 — Day-2 convergence through node replacement

**Result:** PASS

The baseline identity
`sha256:afd862491620adbaeb3c25aa82ae89a3bd748ae5976cf66fbf9613a732ba35bb`
was replaced by test-only profile revision 2 with identity
`sha256:6030632e0a7ce2972566b0b49d4e6bdad1780cd5b714c5635df9c51cd6f8866e`.
Machine identity was resolved through the immutable CAPI chain
`Machine.spec.infrastructureRef` → concrete KubevirtMachine →
`cluster.x-k8s.io/cloned-from-name`; mutable Machine labels were not accepted
as identity authority.

Healthy replacement ordering:

| Role | New Node Ready | Predecessor drain | Result |
|---|---:|---:|---|
| control-plane | 2026-07-29T17:23:01Z | 2026-07-29T17:23:16Z | Ready before drain |
| worker | 2026-07-29T17:22:55Z | 2026-07-29T17:23:00Z | Ready before drain |

The minimum observed healthy capacity was two Ready Nodes. A bounded
control-plane/LB switchover made the workload API unavailable for 17 seconds
(2026-07-29T17:22:21Z–17:22:39Z); it recovered within the 120-second
fail-closed bound. This interruption is retained for the G5 operational
decision and is not hidden by the PASS result.

The deliberately unhealthy revision 3 identity
`sha256:fd0981887afe2af5b3b7acfeac39de71a2029d57811982c4d52fd2a7bf8630ff`
created a new worker Machine and a KubeVirt VM that reported
`ErrorUnschedulable`. The healthy revision-2 worker Machine and Node remained
unchanged and Ready. Reverting the MachineDeployment desired references
restored convergence through the controller without interactive repair.
Failure resources and their PVC/PV state were then absent.

## G4 — ARM64 scope disposition

**Result:** `NOT_APPLICABLE` for the accepted support envelope, not `PASS`

The 2026-07-30 decision limits Flatcar/KubeVirt production consideration to
`amd64`. ARM64, bare-metal, and edge are excluded. Existing ARM64 artifact pins
remain supply-chain verification inputs only and do not assert boot, update,
rollback, or production support.

Any future ARM64 promotion must reopen this boundary and provide the
representative-hardware boot, update, forced-failure, automatic-rollback, and
no-SSH evidence originally defined by G4.

## G5 — Flatcar-on-KubeVirt support decision

**Result:** `CONSTRAINED_ACCEPTED`

[ADR-009](../../adr/ADR-009-flatcar-kubevirt-constrained-support.md) accepts
Flatcar on KubeVirt as an OpenKubes self-supported option only for the pinned
amd64 envelope. Flatcar officially classifies KubeVirt as community support
because its release tests do not run for the platform; the CAPK v0.11.2
Flatcar template is integration guidance, not an upstream support SLA.

The operational risk owner is Kubernauts / OpenKubes Platform Engineering,
with Arash Kaffamanesh accountable for revalidation and stop decisions. The
accepted envelope is Flatcar stable 4593.2.4, Kubernetes v1.34.1, CAPI/CABPK/KCP
v1.13.3, CAPK v0.11.2, KubeVirt v1.8.1, and Cilium 1.19.6 on amd64. The
runtime-validated topology is one control-plane and one worker. Its observed
17-second API switchover requires a maintenance window; uninterrupted API
availability and unvalidated HA/scaled topologies are not claimed.

G5 was an architecture decision, not an implicit deployment action. The later
promotion record enables a separate production profile only through a
fail-closed consumer resolver that enforces this exact envelope.

## Cleanup and final gate state

The guarded cleanup removed the disposable CAPI cluster, namespace, runtime
Secrets, VMs, DataVolumes, PVCs, clone Role/RoleBinding, and all PVs whose
claim namespace was `ok125-flatcar`. The platform-owned golden-image PVC
remained `Bound` with its original UID.

Current gate state:

- G1 Kubernetes bootstrap to Node Ready: `PASS`
- G2 Day-2 node replacement, expected failure, and revert: `PASS`
- G3 provider-scoped bootstrap Secret injection: `PASS`
- G4 representative ARM64 boot/update/rollback: `NOT_APPLICABLE`
  (`amd64-only`; ARM64 excluded, not passed)
- G5 Flatcar-on-KubeVirt support decision: `CONSTRAINED_ACCEPTED`

The constrained amd64 architecture decision is accepted. The historical
candidate remains non-deployable; the separate
`profiles/flatcar-kubevirt/profile.yaml` is the only promoted production input.
