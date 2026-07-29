# OK-97 contract-validation result

**Observed:** 2026-07-28
**Spike disposition:** **Pass with profile constraints** for ADR-Platform-016
contract fit; **do not adopt a production KubeVirt profile yet**.

## Executive decision

Flatcar can satisfy ADR-Platform-016 without changing the contract, provided the
Flatcar profile makes these restrictions normative:

1. SSH may be technically present but is never a supported lifecycle,
   configuration, bootstrap, upgrade, rollback, or recovery authority.
2. Ignition is the first-boot authority. OS-level Day-2 configuration changes
   produce a new versioned input and replace/reprovision the node.
3. Boot images and update payloads are mirrored to platform-owned storage; a
   public Flatcar service is not required at cluster-creation or update time.
4. Kubernetes bootstrap secrets are injected at runtime and are not committed
   to Butane/Ignition or included in reproducible image identity.

This is profile semantics, not a relaxation of the shared contract. No change to
ADR-Platform-016 is recommended.

The production-profile decision remains **no-go** inside this spike. Disposable
KubeVirt first-boot and atomic update/automatic rollback runs now pass, but
Flatcar still describes KubeVirt as not officially supported/tested, and
Kubernetes bootstrap, node replacement, provider-scoped secret injection, and
representative ARM64 evidence remain open. The existing Talos implementation
remains the accepted profile.

## Evidence by Jira review criterion

| ID | Result | Evidence | Remaining adoption gate |
|---|---|---|---|
| E1 Reproducible provisioning | PASS | Checksum-verified Butane v0.28.0 rendered `fixtures/core.bu` twice under `--strict`; both outputs were `sha256:3929ca29de11cb7c6384c4d97082e1f82e0025363903f71bb723ffbeaa97b279` | None for transpilation |
| E2 Equivalent rebuild | PASS (model) | Offline identity check is deterministic and changes when the image digest changes; identity `160f249469e42d2c78476d12a7edfb5b8b29f6d6f0c3b2f981e7e04c987c6960` | Repeat with mirrored image digest and rendered Ignition digest |
| E3 No required SSH mutation | PASS (QEMU + KubeVirt runtime) | Signed Flatcar 4593.2.4 QEMU and KubeVirt images booted from identical Ignition with no guest network, SSH credential, or SSH lifecycle step and emitted `ssh_mutation=false` over serial | Exercise the same boundary during Kubernetes bootstrap and Day-2 replacement |
| E4 Atomic update/rollback | PASS (KubeVirt amd64 runtime) | Two fresh signed `4593.2.3` sources consumed the pinned `4593.2.4` offline payload: the healthy run booted `USR-B` and reached `successful=1`; the forced-failure run observed `USR-B` at `successful=0` and automatically returned to `4593.2.3` on `USR-A` | Repeat on representative ARM64 edge hardware before edge adoption |
| E5 Kubernetes bootstrap | PASS (declarative path) | Strictly valid Butane declares an enabled, idempotence-guarded kubeadm systemd unit | Boot and reach a Kubernetes node-ready condition |
| E6 Provider portability | PASS (QEMU + KubeVirt runtime) | Provider-neutral Ignition digest `99ce84233dab617ef0e5c398b014b08ceecd255fd9e3a0957d29280350db334d` booted under QEMU and KubeVirt; the KubeVirt VM consumed a platform-owned PVC and completed with VMI `Succeeded` | Upstream support status remains a profile risk; add another provider only if adoption scope requires it |
| E7 ARM64 | PASS (artifact/config) | Flatcar publishes ARM64 releases and KubeVirt docs state images are built for amd64 and arm64 | Representative edge hardware boot/update/rollback before edge adoption |
| E8 Secret handling | PASS (static policy) | Secret scan passes; fixture contains no credentials or authorized keys | Select and exercise provider-scoped bootstrap injection |
| E9 Day-2 configuration | PASS WITH CONSTRAINT | Profile classifies OS change as replacement from versioned input | Demonstrate replacement convergence in the selected lifecycle controller |

`PASS (mechanism)` and `PASS (design/static)` establish contract fit. They are not
claims that production runtime behavior was exercised.

## Shared contract vs. Flatcar profile

| Shared ADR-016 guarantee | Flatcar mechanism/restriction |
|---|---|
| Immutable, declarative, API-managed lifecycle | Versioned Butane → Ignition on first boot; lifecycle controller replaces nodes for OS config changes |
| No imperative SSH-based mutation | SSH is excluded as a supported authority even though the service can exist |
| Versioned image identity | Distribution/channel/version/architecture/provider + verified image digest + Ignition digest |
| Transactional upgrade | `update-engine` writes the passive partition; reboot swaps active/passive |
| Sovereign distribution | Mirrored signed boot artifacts plus platform-owned Nebraska/update payload storage |
| amd64 datacenter | Published amd64 artifacts |
| ARM64 constrained edge | Published arm64 artifacts; hardware maturity remains profile evidence |
| A/B unattended rollback at edge | GRUB automatic rollback if the new deployment is not marked successful |

## Source observations

- Flatcar describes Ignition as a versioned, machine-readable first-boot mechanism:
  <https://www.flatcar.org/docs/latest/provisioning/ignition/>
- Flatcar’s Ignition specification documents Butane-to-Ignition v3:
  <https://www.flatcar.org/docs/latest/provisioning/ignition/specification/>
- The updater writes the passive partition before a reboot swaps active/passive:
  <https://www.flatcar.org/docs/latest/updates-releases/releases/update-strategies/>
- Automatic rollback returns to the prior partition when the new boot is not marked
  successful:
  <https://www.flatcar.org/docs/latest/diagnostics/manual-rollbacks/>
- Nebraska can host update payloads without synchronization for an isolated
  environment:
  <https://www.flatcar.org/docs/latest/nebraska/managing-updates/>
- Flatcar publishes signed images and digest manifests:
  <https://www.flatcar.org/docs/latest/updates-releases/releases/verify-images/>
  and <https://www.flatcar.org/docs/latest/reference/supply-chain/>
- Flatcar documents Kubernetes installation through Ignition/systemd-sysext or
  versioned binaries:
  <https://www.flatcar.org/docs/latest/orchestrate/kubernetes/getting-started-with-kubernetes/>
- Flatcar’s KubeVirt guide documents amd64/arm64 images and the current lack of
  official KubeVirt test coverage:
  <https://www.flatcar.org/docs/latest/installing/vms/kubevirt/>
- Current release artifacts are listed for both architectures:
  <https://www.flatcar.org/releases/>
- Butane v0.28.0 release and asset digests:
  <https://github.com/coreos/butane/releases/tag/v0.28.0>

## Reproduction

```sh
make ok97-static
make ok97-evidence
make ok97-runtime-qemu
make ok97-kubevirt-tools
make ok97-render-kubevirt PVC_NAME=<golden-image-pvc> NAMESPACE=<test-namespace>
make ok97-update-tools
OK97_KUBECONFIG=<explicit-kubeconfig> make ok97-runtime-update-kubevirt
```

Expected committed-profile regression result:

```text
profiles/kubevirt/profile.yaml: OK
profiles/kubevirt/machineconfig.yaml: OK
profiles/kubevirt/schematic.yaml: OK
profiles/baremetal/profile.yaml: OK
profiles/edge/profile.yaml: OK
```

Runtime adoption evidence must record image version and digest, provider,
architecture, Ignition digest, pre/post-update versions and active partitions,
failure injection, rollback result, Kubernetes node state, and confirmation that no
SSH mutation was used.

The completed local QEMU run is recorded in
`runtime-qemu-acceptance-record.md`; the bare-metal KubeVirt runs are recorded in
`kubevirt-runtime-acceptance-record.md` and
`kubevirt-update-rollback-acceptance-record.md`. Together they close the amd64
provider runtime portion of E3/E4/E6, but not Kubernetes bootstrap, replacement,
secret injection, or representative ARM64 gates.

## Scope outcome

The spike does not add a production profile or a follow-up ok-linux ADR because
adoption is not yet recommended. It adds only isolated evidence fixtures and
checks. Talos profile files are unchanged, and existing Talos Makefile targets
retain their behavior.
