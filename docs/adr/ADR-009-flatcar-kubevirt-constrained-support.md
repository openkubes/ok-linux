# ADR-009: Constrained Flatcar support on KubeVirt

**Date:** 2026-07-30

**Status:** Accepted

**Decision:** Constrained

**Ticket:** [OK-125](https://kubernauts.atlassian.net/browse/OK-125)

---

## Context

OK-97 established that Flatcar can satisfy the unchanged shared OS Capability
Contract in ADR-Platform-016 when Flatcar-specific profile constraints are
kept outside that contract. OK-125 then produced runtime evidence for:

- declarative CABPK/KCP Ignition bootstrap to Kubernetes `Node Ready`;
- provider-scoped bootstrap Secret transport through CAPK ConfigDrive;
- identity-bound Day-2 node replacement, expected replacement failure, and
  controller-driven revert; and
- cleanup without SSH, guest login, remote shell, package-manager mutation, or
  captured Secret values.

That evidence proves an OpenKubes integration, not an upstream support promise.
At the decision date, the official
[Flatcar KubeVirt documentation](https://www.flatcar.org/docs/latest/deploy/virt-options/kubevirt/)
classifies KubeVirt as community support and states that it is not officially
supported because Flatcar release tests do not run for it. The official
[Flatcar Kubernetes documentation](https://www.flatcar.org/docs/latest/orchestrate/kubernetes/getting-started-with-kubernetes/)
lists KubeVirt among CAPI providers whose Flatcar integration is in progress,
and lists stable-channel Kubernetes 1.34 and Cilium among tested combinations.
[CAPK v0.11.2](https://github.com/kubernetes-sigs/cluster-api-provider-kubevirt/releases/tag/v0.11.2)
publishes a `cluster-template-lb-flatcar.yaml` release asset. The presence of
that template is useful integration guidance; it is not a Flatcar KubeVirt
release-test or support SLA.

Representative ARM64 runtime evidence is not available and is not required for
the envelope selected by this decision. ARM64 is therefore excluded rather
than reported as tested or passed.

ADR-001 remains the default: Talos is the primary OpenKubes host OS. This ADR
adds one constrained optional implementation profile and does not change any
Talos profile, artifact, renderer, or lifecycle behavior. ADR-Platform-016
remains the sole owner of shared OS contract semantics.

## Decision

> OpenKubes accepts Flatcar on KubeVirt as a self-supported, constrained
> production option only inside the exact amd64 envelope below.

The decision outcome is `constrained`, not a claim of official upstream
support. OpenKubes owns the integration risk created by Flatcar's missing
KubeVirt release tests.

### Operational risk owner

- **Organisation:** Kubernauts / OpenKubes Platform Engineering
- **Accountable owner:** Arash Kaffamanesh
- **Responsibility:** approve revalidation results, halt new provisioning when
  the envelope is invalidated, coordinate upstream reports, and accept or
  reject temporary operational risk

### Accepted support envelope

| Dimension | Accepted value |
|---|---|
| OS | Flatcar Container Linux stable `4593.2.4` |
| Architecture | `amd64` only |
| Provider | KubeVirt only |
| Kubernetes | `v1.34.1` only |
| CAPI / CABPK / KCP | `v1.13.3` |
| CAPK | `v0.11.2` |
| KubeVirt | `v1.8.1` |
| Cilium | `1.19.6`, OK-125 Flatcar values |
| Bootstrap | CABPK Ignition through Secret-backed CAPK ConfigDrive |
| Image | platform-owned, digest-bound OK-125 golden-image PVC |
| Runtime-validated topology | one control-plane and one worker |
| API availability | no continuous control-plane API SLO during single-control-plane replacement |

The observed 17-second workload API interruption during the control-plane
replacement is accepted only for this non-HA topology and must be covered by a
maintenance window. No zero-downtime or HA-topology claim is made.

### Lifecycle and recovery boundary

- Day-2 OS/profile changes produce a new canonical identity and immutable CAPI
  templates.
- Convergence occurs by node replacement. A healthy predecessor remains until
  its successor is Ready.
- A failed replacement is recovered by reverting declared template references
  and allowing controllers to reconcile.
- In-place package installation, interactive guest repair, SSH, a remote shell,
  or direct mutation of a running node is outside the supported lifecycle.
- Flatcar's in-guest automatic update mechanism is not the OpenKubes cluster
  lifecycle authority. Production version changes use a newly verified,
  digest-bound image and node replacement.

### Explicit exclusions

- ARM64, bare-metal, edge, and providers other than KubeVirt;
- HA or scaled topologies not covered by the OK-125 runtime evidence;
- a Kubernetes, Flatcar, CAPI, CAPK, KubeVirt, Cilium, Butane/Ignition, storage,
  or golden-image version/digest outside the accepted envelope;
- public or floating image references during cluster creation;
- vendor-backed Flatcar-on-KubeVirt support or an upstream release-test claim;
- uninterrupted workload API availability during the validated non-HA
  control-plane replacement.

Static ARM64 artifact pins remain supply-chain inputs only. They do not make
ARM64 deployable and do not satisfy runtime acceptance.

## Revalidation triggers

The constrained decision becomes invalid, and new provisioning must stop,
when any of the following changes:

- Flatcar version, channel, architecture, image digest, signing key, update
  payload, OEM payload, or golden-image composition;
- Kubernetes version or verified binary bundle, container runtime behavior, or
  Cilium version/values;
- CAPI, CABPK, KCP, CAPK, KubeVirt, CDI, or their relevant feature gates;
- Butane version, Flatcar config specification, CABPK Ignition rendering, or
  ConfigDrive Secret transport;
- management-cluster storage class, golden-image PVC identity, KubeVirt
  scheduling/storage behavior, or the supported topology;
- the upstream Flatcar KubeVirt support statement or a relevant security
  incident.

Revalidation must reproduce the affected in-scope OK-125 gates. Architecture
or provider expansion requires its own runtime evidence; a static artifact
verification is insufficient.

## Promotion boundary

This ADR records the G5 architecture decision. It does not itself enable the
ordinary `ok-cluster` lifecycle path. The candidate stays non-deployable until
an explicit, reviewed promotion change enforces the exact envelope above.
Reviewing or merging this ADR must not silently widen the type allowlist,
enable ARM64, or mutate a live management/workload cluster.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Accept Flatcar/KubeVirt without constraints | Confuses successful OpenKubes evidence with absent upstream KubeVirt release testing |
| Require ARM64 G4 before any decision | ARM64 is outside the selected datacenter/KubeVirt production envelope |
| Reject Flatcar/KubeVirt | G1-G3 demonstrate a useful declarative amd64 path with bounded, understood risk |
| Treat the CAPK Flatcar template as a support guarantee | A release asset is integration guidance, not a Flatcar release-test or SLA |
| Change ADR-Platform-016 for Flatcar | Shared contract semantics must remain OS- and provider-neutral |

## Consequences

**Positive:**

- amd64 Flatcar adoption can proceed without pretending that upstream provides
  official KubeVirt support.
- The accepted versions, lifecycle, risk owner, and stop conditions are
  auditable and fail closed.
- ARM64 and future version/provider expansion cannot inherit an unsupported
  PASS from amd64 evidence.

**Negative / trade-offs:**

- OpenKubes owns reproduction, mitigation, and upgrade validation for this
  integration.
- Every component change named above can suspend new Flatcar provisioning
  until revalidated.
- The validated non-HA topology permits a bounded API interruption during
  control-plane replacement.

**Neutral:**

- Talos remains the default and is unchanged.
- Existing ARM64 artifact verification remains useful but is not runtime
  support evidence.
