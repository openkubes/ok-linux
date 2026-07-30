# OK-125 Flatcar production-adoption evidence plan

**Status:** executed; G1–G3 passed, G4 is out of the amd64-only envelope, G5 is
constrained-accepted, and the exact ordinary lifecycle is promoted

**Ticket:** [OK-125](https://kubernauts.atlassian.net/browse/OK-125)

**Predecessor:** [OK-97](https://kubernauts.atlassian.net/browse/OK-97)

**Prepared:** 2026-07-29

**Current execution state:** the digest-pinned amd64 golden image was published
create-only to `ok-images/flatcar-stable-4593-2-4-amd64-kubevirt` on 2026-07-29.
G1, G2, and G3 subsequently passed on the disposable KubeVirt runtime and are
recorded in `runtime-acceptance-record.md`. On 2026-07-30, ADR-009 excluded
ARM64 from the accepted envelope (`G4: NOT_APPLICABLE`) and constrained-accepted
G5. The historical candidate remains non-deployable. The reviewed promotion
record enables only `profiles/flatcar-kubevirt/profile.yaml` through an
ok-cluster resolver that enforces the exact envelope.

## Decision boundary

OK-97 proved that Flatcar can fit the unchanged OS Capability Contract from
ADR-Platform-016 when explicit profile constraints are applied. OK-125 decides
whether those constraints can be implemented and operated well enough for a
production profile.

This work MUST NOT:

- weaken or reinterpret an ADR-Platform-016 guarantee to make Flatcar pass;
- change existing Talos profile behavior;
- make SSH, a remote shell, or a package manager a supported lifecycle
  authority;
- place Flatcar- or KubeVirt-specific fields in the shared OS contract;
- commit bootstrap credentials, include secret values in image identity, or
  emit them into evidence or logs;
- claim a runtime or architecture gate as passed from static configuration
  alone.

The G5 decision did not itself enable production deployment. The subsequent
promotion enables only the exact ADR-009 profile; attempts to widen its
architecture, provider, versions, topology, identity, or lifecycle fail closed.

## Ownership and separation

| Repository/layer | Owns in OK-125 | Must not own |
|---|---|---|
| `openkubes` | The unchanged platform contract and, only if required, a generic consumer reference to a versioned OS profile/identity | Flatcar mechanisms, Butane/Ignition fragments, image URLs, KubeVirt transport details |
| `ok-linux` | This evidence plan, Flatcar profile semantics, image identity, pinned artifacts, golden-image publication, conformance results, and the final implementation-profile ADR | Cluster lifecycle orchestration or provider credentials |
| `ok-cluster` | CAPI/CABPK/KCP/CAPK orchestration, provider-scoped bootstrap transport, KubeVirt templates, node replacement, readiness waits, and cleanup | OS contract changes, OS image construction, or duplicated Flatcar profile truth |

Provider-neutral OS identity and profile inputs cross the boundary from
`ok-linux` to `ok-cluster`. KubeVirt transport and CAPI lifecycle state remain
provider/profile semantics in `ok-cluster`.

## Frozen starting point

The implementation branches were created from these clean bases:

| Repository | Base commit |
|---|---|
| `ok-linux` | `41a8230` |
| `openkubes` | `f74e5e5` |
| `ok-cluster` | `f03ed6f` |

Observed on the `ok-infra` mother cluster before implementation:

| Component | Observed version/state |
|---|---|
| CAPI, CABPK, KCP | `v1.13.3` |
| CAPK | `v0.11.2` |
| KubeVirt | `v1.8.1` |
| `KubeadmConfig.spec.format` schema | accepts `cloud-config` and `ignition` |
| CABPK `KubeadmBootstrapFormatIgnition` | `false` |
| KCP `KubeadmBootstrapFormatIgnition` | `false` |

The disabled feature gates are a precondition to fix declaratively. They are not
permission for a one-off production patch. Both controllers must be configured
by the versioned management bootstrap path, and the rendered result must be
testable before it is applied.

## Current gate state

| Gate | Initial state | Final disposition |
|---|---|---|
| G1 Kubernetes bootstrap to `Node Ready` | `NOT_TESTED` | runtime `PASS` |
| G2 Day-2 convergence through node replacement | `NOT_TESTED` | happy-path and failed-replacement `PASS` |
| G3 Provider-scoped bootstrap secret injection | `NOT_TESTED` | runtime boundary `PASS` |
| G4 Representative ARM64 boot/update/rollback | `NOT_TESTED` | `NOT_APPLICABLE`: ARM64/edge excluded from the amd64-only envelope |
| G5 Flatcar-on-KubeVirt support decision | `NOT_DECIDED` | `CONSTRAINED_ACCEPTED` by ADR-009 |

`NOT_TESTED`, `NOT_DECIDED`, and `NOT_APPLICABLE` are never serialized as
runtime `PASS`.

## Planned command contract

The following targets are the public command contract to implement. A planned
target that does not exist yet is incomplete evidence, not a skipped pass.

### `ok-linux`

```sh
make ok125-static
make ok125-artifacts ARCH=amd64
make ok125-artifacts ARCH=arm64
make ok125-golden-image
make ok125-golden-qemu
make ok125-publication-preflight OK125_KUBECONFIG=<explicit-path>
make ok125-publish-kubevirt \
  OK125_KUBECONFIG=<explicit-path> \
  OK125_APPLY=yes
make ok125-evidence
```

- `ok125-static` validates contract/profile separation, versioned identity,
  pinned inputs, no committed secrets, no supported SSH lifecycle path, and
  unchanged Talos files.
- `ok125-artifacts` verifies signatures and digests before accepting an
  architecture-specific Flatcar image, update payload, OEM payload, Kubernetes
  sysext, or Kubernetes binary artifact.
- `ok125-golden-image` composes the verified amd64 Flatcar KubeVirt image and
  verified Kubernetes binaries under `/opt/bin` twice on the pinned Linux
  builder. Both complete standalone qcow2 files must be byte-identical; the
  signed A/B USR partitions are not modified.
- `ok125-golden-qemu` boots that exact digest through a KubeVirt-compatible
  `cloudInitConfigDrive` with external networking disabled and SSH masked by the
  smoke fixture. It verifies the embedded file digests and executes the pinned
  kubeadm, kubelet, and kubectl binaries. This is image evidence, not G1/G3.
- `ok125-publish-kubevirt` publishes the verified amd64 image to explicitly
  named platform-owned storage after `ok125-publication-preflight` succeeds.
  It creates the previously absent namespace and PVC exactly once, refuses an
  existing target, and never applies, patches, overwrites, or deletes a
  Kubernetes object. A partial failure is retained for manual inspection.
  Cluster creation must not require a public Flatcar, GitHub, or Kubernetes
  endpoint.

The publication target is initially a fail-closed boundary: it exits
`BLOCKED` without mutating Kubernetes until clean artifact, golden-image, and
offline-boot evidence for the current source commit exists and a reviewed
create-only uploader is enabled. Publishing the verified upstream Flatcar base
image alone would not satisfy G1 and is forbidden.

### Artifact trust decision

The `flatcar/sysext-bakery` Kubernetes `v1.34.1` release is not an accepted
input because that release provides neither a verifiable release signature nor
a GitHub artifact attestation. The artifact target therefore verifies the
official Kubernetes `kubeadm`, `kubelet`, and `kubectl` binaries with their
published SHA-256 values and keyless Cosign certificates. Their canonical,
architecture-specific bundle identity is an input to the Flatcar profile
identity.

Flatcar boot images are verified with the official image-signing key and an
exact primary fingerprint. Update and OEM payloads are verified separately
with the embedded `update_engine` RSA signature and a public key reproducibly
extracted from the signed Flatcar image. Availability of an ARM64 artifact is
artifact evidence only; it does not satisfy the representative-hardware gate
G4.
- `ok125-evidence` aggregates committed static and captured runtime results and
  derives the overall status from the individual gates.

### `ok-cluster`

```sh
make ok125-render CLUSTER=ok125-flatcar
make ok125-node-ready \
  CLUSTER=ok125-flatcar \
  OK125_KUBECONFIG=<explicit-path>
make ok125-replacement \
  CLUSTER=ok125-flatcar \
  OK125_KUBECONFIG=<explicit-path>
make ok125-cleanup \
  CLUSTER=ok125-flatcar \
  OK125_KUBECONFIG=<explicit-path>
```

- `ok125-render` is offline and deterministic. It renders a disposable
  `TYPE=flatcar` cluster from the versioned `ok-linux` profile without applying
  anything.
- `ok125-node-ready` runs G1 and G3 on a one-control-plane, one-worker
  disposable cluster.
- `ok125-replacement` runs the G2 healthy replacement and failed-replacement
  cases.
- `ok125-cleanup` accepts only the exact test cluster name and explicit
  kubeconfig, inventories targets before deletion, and verifies storage and
  namespace cleanup.

The ordinary user-facing lifecycle may later reuse the proven implementation.
The evidence targets remain bounded so that production adoption cannot be
claimed from an unrelated cluster run.

## Gate G1 — Kubernetes bootstrap to `Node Ready`

### Required implementation

1. Enable `KubeadmBootstrapFormatIgnition` declaratively for both CABPK and KCP
   in the management bootstrap render.
2. Add a Flatcar cluster implementation profile to `ok-cluster`; do not alias
   it to the Ubuntu profile.
3. Configure `KubeadmControlPlane.kubeadmConfigSpec` and worker
   `KubeadmConfigTemplate` with `format: ignition`.
4. Keep Flatcar-specific Ignition additions in the Flatcar profile. Dynamic
   kubeadm init/join material comes from CABPK.
5. Use `virtualMachineBootstrapCheck.checkStrategy: none`. An SSH readiness
   check is forbidden.
6. Consume the platform-owned, digest-bound Flatcar golden image published by
   `ok-linux`.
7. Supply pinned Kubernetes/container-runtime artifacts without a public
   download during cluster creation.
8. Install the selected CNI through a declared Flatcar CNI profile, then wait
   for all expected nodes to become `Ready`.

### Runtime topology

- mother cluster: explicit `OK125_KUBECONFIG`, initially `ok-infra`;
- namespace and CAPI cluster name: exactly `ok125-flatcar`;
- topology: one control-plane node and one worker;
- architecture/provider: `amd64` / KubeVirt;
- guest network: enabled because Kubernetes bootstrap requires it;
- guest access: no SSH credential, password, guest login, remote shell, or
  Guest Agent mutation path.

### Pass criteria

- CABPK and KCP report the Ignition feature gate enabled from their rendered
  controller arguments.
- Server-side dry-run/schema validation accepts the rendered resources.
- Each generated bootstrap object reaches `Ready` and publishes a runtime data
  Secret reference.
- The control-plane API becomes reachable through the declared endpoint.
- Exactly one control-plane node and one worker appear with `Ready=True`.
- Reported node OS is Flatcar and the Kubernetes version matches the declared
  version.
- CAPI Machines reach their ready/running state and each Node has the expected
  KubeVirt ProviderID.
- Cilium health passes using the Flatcar-specific values; no Talos or Ubuntu
  CNI branch is selected accidentally.
- The complete lifecycle trace contains no SSH or imperative guest mutation.

Any missing node, missing/mismatched ProviderID, bootstrap retry loop, public
artifact fetch, interactive recovery step, or false success status fails G1.

## Gate G3 — provider-scoped bootstrap secret injection

G3 is exercised in the same runtime as G1, but has independent evidence and
status.

### Boundary

- CABPK generates per-Machine kubeadm credentials and bootstrap data at runtime
  in the management cluster.
- CAPK transports the referenced bootstrap payload to the KubeVirt VM through
  ConfigDrive.
- Flatcar consumes the resulting Ignition on first boot.
- Vault/VSO is not a prerequisite for this bootstrap chain. Post-bootstrap
  application secret delivery is a different capability.

### Pass criteria

- No bootstrap token, certificate private key, password, authorized key, or
  complete bootstrap payload exists in Git.
- Rendered, committed manifests contain references and non-secret identity
  only.
- Runtime bootstrap Secrets have expected owner references and are scoped to
  the disposable cluster namespace.
- The KubeVirt VM consumes a Secret-backed ConfigDrive; generated secret values
  are not copied inline into committed manifests.
- Logs and committed evidence record only Secret name/UID, key names, owner
  references, and lifecycle state. Secret values and content digests are not
  recorded.
- Image and Ignition identity exclude runtime credentials.
- Cleanup removes the disposable runtime Secrets with their owning resources.

A secret-content hash is also prohibited: it can become a verification oracle
and is not needed to prove the transport boundary.

## Gate G2 — Day-2 convergence through node replacement

G2 starts only after G1 and G3 pass.

### Required cases

1. **Healthy replacement**
   - change one declared, versioned Flatcar OS/profile input;
   - produce a new identity and immutable infrastructure template reference;
   - reconcile control-plane and worker nodes through CAPI replacement;
   - observe each replacement become `Ready` with the new identity before its
     predecessor is removed.
2. **Failed replacement**
   - select a declaratively invalid or deliberately unhealthy replacement
     input without modifying the existing node;
   - prove that the existing healthy node remains available and is not mutated;
   - revert the desired input and converge through the controller;
   - do not repair the failed guest interactively.

### Pass criteria

- A changed identity creates replacement resources; it never edits the running
  guest OS in place.
- Event timestamps establish: create replacement, bootstrap, new Node
  `Ready`, then remove predecessor.
- The new Node carries the correct ProviderID and declared OS identity.
- The failed case preserves the last healthy capacity within the declared
  availability policy and reports failure rather than false convergence.
- Reverting desired state restores convergence without SSH, package-manager
  changes, or guest login.
- No orphaned VM, PVC/PV, DataVolume, bootstrap Secret, Machine, or namespace
  remains after cleanup.

The ProviderID behavior documented in OK-17 is an explicit assertion here, not
an assumed provider property.

## Gate G4 — representative ARM64 boot, update, and rollback

Static artifact availability is insufficient. Edge approval requires a run on
representative ARM64 hardware with its real boot firmware and storage path.

### Required evidence

- hardware model, CPU architecture, firmware, boot medium, storage device, and
  power-loss assumptions;
- verified source image, update payload, OEM/profile payload, and their
  signatures/digests;
- rendered Ignition digest and versioned profile identity;
- initial version and active partition;
- healthy update to the passive partition and successful new boot;
- a declaratively forced unhealthy deployment that remains unaccepted;
- unattended return to the previous version/partition;
- final health marker and proof that no SSH recovery occurred.

The 2026-07-30 ADR-009 decision excludes ARM64 and edge from the accepted
production envelope. G4 is therefore `NOT_APPLICABLE`, not `PASS`. Static ARM64
artifact pins do not grant runtime support. Any future ARM64 or edge promotion
must restore G4 as a required gate and execute all evidence above.

## Gate G5 — Flatcar-on-KubeVirt support decision

G5 is a human architecture and operations decision informed by G1–G4. It is
recorded in a new `ok-linux` implementation-profile ADR, not by editing
ADR-Platform-016.

The record must:

- cite the upstream Flatcar and CAPK support/test statements at the decision
  date;
- distinguish "works in OpenKubes evidence" from "officially supported and
  release-tested upstream";
- name the operational risk owner;
- choose `accepted`, `constrained`, or `rejected`;
- state supported Flatcar version/channel, architecture, provider, Kubernetes
  version range, and rollback/replacement policy;
- define revalidation triggers for Flatcar, CAPI/CABPK/KCP, CAPK, KubeVirt,
  Kubernetes, Butane/Ignition, and golden-image changes;
- state the envelope scope of the decision.

Only an accepted or explicitly constrained decision with satisfied in-scope
runtime gates permits a profile status to move from `spike-only`.

### Recorded decision

ADR-009 records `CONSTRAINED_ACCEPTED` for an exact, self-supported amd64
Flatcar/KubeVirt envelope. It names Kubernauts / OpenKubes Platform Engineering
as operational risk owner and Arash Kaffamanesh as accountable owner. It also
records the absent upstream KubeVirt release tests, the observed 17-second
single-control-plane API switchover, lifecycle/recovery boundaries, exclusions,
and component-level revalidation triggers.

The historical candidate remains `deployable: false`. The reviewed promotion
creates a separate `deployable: true` production profile and opens the ordinary
`ok-cluster` type allowlist only through a resolver that enforces the exact
envelope.

## Shared-contract and Talos regression gates

Run before and after every implementation tranche:

```sh
# ok-linux
make ok97-static
make ok97-evidence
git diff --check

# ok-cluster
python3 tests/ok106_contract_test.py
git diff --check

# openkubes
git diff --check
```

Additionally:

- `openkubes/architecture/decisions/ADR-Platform-016-os-capability-contract.md`
  must remain byte-for-byte unchanged from `f74e5e5` unless a separately
  approved contract change is opened outside OK-125.
- Existing `ok-linux` Talos profiles and their behavior must remain unchanged
  from `41a8230`.
- Existing `ok-cluster` Talos render output and the OK-106 provider-portability
  contract test must remain green from `f03ed6f`.
- Any new shared consumer field must be generic (for example a versioned OS
  profile/identity reference), never `flatcar`, `butane`, `ignition`, or a
  KubeVirt image URL.

The static forbidden-command scan is evidence hygiene, not a security boundary.
Runtime topology, controller ownership, and lifecycle observations are the
authoritative no-SSH evidence.

## Evidence artifacts

Generated evidence is written under:

```text
docs/adoption/OK-125/.evidence/
```

Generated secrets, kubeconfigs, VM disks, controller dumps containing secret
data, and raw bootstrap payloads are never committed. Curated acceptance records
may be committed beside this plan after redaction and verification.

Every machine-readable gate result includes:

- schema version, gate ID, derived status, UTC start/end timestamps;
- repository commits and dirty-state assertion;
- architecture, provider, component versions, cluster and namespace;
- declared profile/image/Ignition/Kubernetes identities and safe digests;
- command/automation entry point;
- observed CAPI, VM, Node, update, replacement, and cleanup states as applicable;
- boolean assertions for SSH lifecycle use and secret-value capture;
- explicit `NOT_TESTED`, `FAIL`, or `NOT_DECIDED` entries for incomplete gates.

The aggregate runtime result is `PASS` only when every runtime gate required by
the final envelope-scoped adoption decision passes and all regression gates
remain green. An explicitly excluded architecture is `NOT_APPLICABLE`, never a
runtime `PASS`.

## Cleanup and stop conditions

- Every live target requires an explicit kubeconfig path. It must not silently
  use the current kubectl context.
- Destructive cleanup accepts only the exact `ok125-flatcar` test scope and
  lists resolved resources before deletion.
- Existing host nodes, namespaces, golden images, and non-OK-125 volumes are
  never cleanup targets.
- Stop before mutation if the worktree is dirty, versions differ from the
  recorded preflight without review, the target namespace already contains
  unrelated resources, or required cleanup identity cannot be resolved.
- Stop the runtime and preserve redacted diagnostics on any false status,
  unexpected external fetch, secret disclosure, SSH dependency, ProviderID
  mismatch, or loss of existing healthy capacity.

## Execution order

1. Implement offline validators and deterministic render tests.
2. Implement declarative CABPK/KCP feature-gate configuration and Flatcar render
   semantics.
3. Run G1 and G3 together on the disposable amd64 KubeVirt cluster.
4. Run G2 healthy and failed replacement cases.
5. Decide the production envelope: exclude ARM64/edge, making G4
   `NOT_APPLICABLE` rather than `PASS`.
6. Record G5 as `CONSTRAINED_ACCEPTED` in ADR-009.
7. Update OK-125 with linked commits, PRs, curated evidence, cleanup result, and
   the final disposition; promote the ordinary lifecycle only through an
   explicit reviewed, fail-closed profile resolver.

No production-profile code or live controller change precedes review of this
plan.
