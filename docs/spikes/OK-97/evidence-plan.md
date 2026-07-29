# OK-97 executable evidence plan

**Timebox:** 3–5 engineering days
**Outcome:** a contract-conformance decision with reproducible evidence, not a
production-ready Flatcar implementation

## Decision question

Can Flatcar implement the OS Capability Contract in ADR-Platform-016 unchanged,
without weakening the declarative lifecycle or no-imperative-mutation guarantees?

The SSH question is evaluated at three distinct layers:

1. **Shared OS capability contract:** the supported lifecycle MUST NOT require SSH,
   and desired state MUST remain versioned and machine-readable.
2. **Flatcar implementation policy:** an SSH service may technically exist.
3. **Flatcar operational constraint:** SSH MUST NOT be documented, automated, or
   accepted as an installation, configuration, upgrade, rollback, recovery, or
   Kubernetes-bootstrap authority. A path that needs SSH fails the spike.

No check in this spike may amend or reinterpret ADR-Platform-016 to obtain a pass.
Talos profiles and their existing Makefile paths are regression fixtures and must
remain byte-for-byte unchanged.

## Source baseline

- `openkubes/architecture/decisions/ADR-Platform-016-os-capability-contract.md`
  is the normative shared contract.
- `openkubes/architecture/decisions/ADR-Platform-012-air-gapped-image-mirroring.md`
  supplies the sovereign-distribution requirement.
- `openkubes/architecture/decisions/ADR-Platform-014-constrained-edge-profile.md`
  supplies edge-only requirements. They are not silently promoted to all envelopes.
- Jira OK-97 review comment dated 2026-07-28 supplies the nine evidence areas and
  the four permitted outcomes.
- Existing `profiles/kubevirt`, `profiles/baremetal`, and `profiles/edge` content
  is the Talos behavior baseline.

## Evidence model

The spike keeps three kinds of assertions separate:

- **contract assertions:** implementation-neutral guarantees copied from
  ADR-Platform-016;
- **profile assertions:** Flatcar mechanisms and restrictions used to meet them;
- **observations:** command output or cited upstream documentation demonstrating
  whether a profile assertion is true.

Each automated check emits a machine-readable result. A criterion passes only when
all required automated checks pass and every required manual observation has a
source or captured run record. “Not tested” is not a pass.

## Review criteria → executable evidence

| ID | Jira review criterion | Contract/profile scope | Executable or captured evidence | Pass gate |
|---|---|---|---|---|
| E1 | Reproducible Butane/Ignition provisioning | shared: versioned machine-readable desired state; Flatcar: Butane/Ignition | Render the same pinned Butane input twice with a pinned Butane release; compare SHA-256 digests; validate both rendered Ignition documents | Both renders are valid and byte-identical; versions and input digest are recorded |
| E2 | Equivalent rebuild from the same declarative input | shared: versioned image identity; Flatcar: image + Ignition identity | Compute the profile identity twice from canonical profile metadata, image digest, and rendered Ignition digest; compare identities | Identical input produces identical identity; changing image or config changes identity |
| E3 | Installation and change paths without required SSH mutation | shared contract plus Flatcar operational constraint | Heuristic static deny-list lint of spike automation/docs for `ssh`, `scp`, remote shell, package-manager mutation, and ad-hoc `/etc` writes; manual lifecycle trace from provisioning through replacement | No supported step invokes SSH or a parallel mutation authority; Day-2 OS changes use replacement/reprovision or an explicitly declarative supported mechanism |
| E4 | Atomic update and rollback/recovery | shared: transactional upgrade; edge: A/B unattended rollback | Capture upstream mechanism evidence; in a disposable VM, record active/passive partition and version before update, after update, and after forced rollback/failure | No partially upgraded booted state; previous deployment remains bootable. Edge pass additionally requires unattended rollback evidence |
| E5 | Kubernetes bootstrap path | shared: OS is usable for Kubernetes nodes; Flatcar profile semantics | Validate declarative systemd/containerd/kubelet or kubeadm bootstrap units in rendered Ignition; VM run records service state and node bootstrap without SSH mutation | Bootstrap inputs are declarative and versioned; no SSH mutation is required |
| E6 | Provider portability | profile semantics | Validate a provider-neutral core plus provider overlays; render at least KubeVirt/QEMU and one non-KubeVirt target without changing shared core | Provider differences are isolated to overlays/Provider Values; shared contract and core config remain unchanged |
| E7 | ARM64 support | edge contract | Verify pinned release artifacts and signatures/digests for both amd64 and arm64; render/validate ARM64 provider input; hardware/VM boot is a separate captured observation | Artifact and declarative config evidence pass; constrained-edge recommendation remains conditional until representative ARM64 boot/update evidence exists |
| E8 | Secret handling | shared declarative lifecycle; Flatcar profile constraint | Scan committed Butane/Ignition/profile fixtures for private keys, tokens, passwords, inline credentials, and plaintext secret payloads; document bootstrap secret injection boundary | No secret value is committed or included in reproducible identity inputs; references/injection are explicit and provider-scoped |
| E9 | Day-2 configuration after first boot | shared: desired-state authority and no imperative mutation; Flatcar profile semantics | Classify each supported Day-2 change as reboot/update, declarative unit/config refresh, or node replacement; deny unclassified mutable changes | Every supported change has one declarative authority and a convergence/recovery path; SSH is never the answer |

## Planned commands

The first implementation step after this plan is reviewed into the worktree will add
an isolated spike harness. The intended interface is:

```sh
make -C ok-linux ok97-static
make -C ok-linux ok97-tools
make -C ok-linux ok97-render
make -C ok-linux ok97-evidence
make -C ok-linux ok97-runtime-tools
make -C ok-linux ok97-runtime-qemu
make -C ok-linux ok97-kubevirt-tools
make -C ok-linux ok97-render-kubevirt \
  PVC_NAME=<platform-owned-golden-image-pvc> NAMESPACE=<test-namespace>
make -C ok-linux ok97-update-tools
OK97_KUBECONFIG=<explicit-kubeconfig> \
  make -C ok-linux ok97-runtime-update-kubevirt
```

- `ok97-static` is offline and required on every change.
- `ok97-tools` downloads Butane v0.28.0, verifies the official per-platform SHA-256,
  and stores it in the ignored spike tool directory.
- `ok97-render` uses that pinned tool binary and writes only ignored run artifacts.
  `ok97-evidence` bootstraps the tool and composes the static and render checks.
- `ok97-runtime-tools` downloads Flatcar 4593.2.4, pins the official signing-key
  fingerprint, verifies the image signature, and records the image digest.
- `ok97-runtime-qemu` boots a fresh copy with no NIC or SSH transport, captures
  Ignition and A/B partition evidence through the serial device, and powers off.
- `ok97-kubevirt-tools` downloads the provider-specific
  `flatcar_production_kubevirt_image.qcow2`, checks the same pinned Flatcar signing
  key, verifies the detached signature, and records the image digest. The generic
  QEMU OEM image is not a valid substitute for the ConfigDrive profile.
- `ok97-render-kubevirt` embeds the same strictly rendered Ignition in a stopped
  KubeVirt VM that consumes an existing platform-owned PVC and has no pod interface.
- A captured KubeVirt runtime run additionally requires server-side schema
  validation, a locally uploaded platform-owned PVC, serial markers, VMI
  `Succeeded`, and verified deletion of namespace, PVs, and backing storage.
- `ok97-update-tools` verifies pinned `4593.2.3` QEMU and KubeVirt source images,
  then caches the pinned `4593.2.4` offline update and provider OEM payloads.
- `ok97-runtime-update-kubevirt` uses two fresh source disks to exercise one
  healthy update and one declaratively injected failed-target rollback. It
  records both slot transitions without a guest network, SSH, or Guest Agent
  mutation.
- The QEMU smoke target does not claim to exercise update or rollback.
- `ok97-evidence` summarizes automated results and reports missing manual evidence
  as `NOT_TESTED`, never as success.

The deny-list is evidence hygiene, not a security boundary; runtime topology and
lifecycle observations remain authoritative. The credential-free static KubeVirt
render intentionally uses inline `cloudInitConfigDrive.userData` for a
self-contained artifact. The update runtime uses
`cloudInitConfigDrive.secretRef` with KubeVirt v1.8.1's required `userdata` key to
exercise that controller transport. The referenced value is still versioned
Ignition without credentials; this does not claim to validate secret injection.

The spike harness must live under `docs/spikes/OK-97/` or `scripts/spikes/OK-97/`.
It must not alter the existing `show`, `show-all`, `build`, or `verify` targets.

## E4 update and rollback execution matrix

The E4 runtime uses pinned stable amd64 artifacts:

- source image: either the QEMU or KubeVirt artifact for `4593.2.3`;
- target payload: `4593.2.4/flatcar_production_update.gz`;
- provider profile payload: the matching `4593.2.4/oem-{qemu,kubevirt}.gz`;
- payload delivery: a host-local or platform-owned read-only disk with no guest
  NIC or SSH;
- configuration authority: a strictly rendered Butane/Ignition fixture.

The source image signature and pinned Flatcar image-signing fingerprint are checked
before either run. The target OS and provider-specific OEM payload digests are
recorded before attachment, and Flatcar's baked-in update key must accept both
through `flatcar-update`; bypass flags that weaken payload validation are
forbidden. Requiring a provider-matched OEM extension is Flatcar provider profile
semantics and does not extend the shared OS contract.

Two fresh copies of the same source image are required:

| Run | Required observations | Pass gate |
|---|---|---|
| Healthy update | source reports `4593.2.3` on `USR-A`; staging reports `UPDATED_NEED_REBOOT` and `USR-B` with higher priority/one try; target reports `4593.2.4` on `USR-B`; `update-engine` marks the target successful | No mixed booted version; source remains intact; target is `successful=1`; guest self-powers off |
| Forced failed boot | same source/staging observations; an Ignition-installed health gate prevents `update-engine` from marking `USR-B`; an Ignition-installed timer reboots the unaccepted target; GRUB returns to `4593.2.3` on `USR-A` | Failed target was observed on `USR-B` with `successful=0`; rollback is automatic; final active slot/version match the original source; guest self-powers off |

Each run must emit serial phase markers, `VERSION_ID`, `rootdev -s /usr`, and the
`cgpt` attributes for both USR partitions. The harness fails on a missing,
duplicated, or out-of-order phase. It must not log in to the guest, use Guest Agent
mutation, invoke SSH, or reach a public update service.

## Talos regression guard

Before adding Flatcar artifacts, capture:

```sh
git -C ok-linux diff --exit-code -- \
  Makefile profiles/kubevirt profiles/baremetal profiles/edge
make -C ok-linux show PROFILE=kubevirt
```

After the spike, the existing profile files must still have no diff. The existing
`show PROFILE=kubevirt` output and exit status must be unchanged. Any generalized
schema or target that requires rewriting a Talos profile is out of scope for OK-97.

## Decision rubric

1. **Pass:** every applicable ADR-016 guarantee passes unchanged.
2. **Pass with profile constraints:** ADR-016 passes unchanged, but Flatcar requires
   explicit restrictions such as SSH not being a supported configuration authority.
3. **Contract clarification required:** evidence exposes real ambiguity or
   Talos-specific wording in ADR-016. The spike records it but does not edit ADR-016.
4. **Fail:** Flatcar requires an imperative lifecycle or cannot meet another
   applicable guarantee.

The recommendation must identify datacenter and constrained-edge results separately.
A datacenter pass cannot be presented as an edge pass without ARM64 and unattended
A/B rollback evidence.

## Non-goals

- Production hardening or production multi-OS support
- Replacing or benchmarking Talos
- A universal Linux management layer
- Editing ADR-Platform-016
- Refactoring existing Talos profiles
- Treating vendor claims alone as runtime evidence
