# OK-130 Talos Golden-Image evidence plan

## Boundary

`ok-linux` owns the Talos profile, schematic, boot-artifact digest and
platform-owned publication identity. `ok-cluster` owns KubeVirt consumer
rendering, least-privilege clone authorization and cluster cleanup. Shared OS
contract semantics and Flatcar-specific profile semantics are unchanged.

## Pinned source

- Talos: `v1.9.6` (replacement target from `v1.9.5`)
- schematic:
  `ce4c980550dd2ab1b17bbf2b08801c7eb59418eafe8f279833297925d67c7515`
- architecture: `amd64`
- asset: `openstack-amd64.qcow2`
- bytes: `98861056`
- SHA-256:
  `11d7cbe34417199e6bad2fe455b79eb4e6c5e51d455be561aa686d317bf2b364`
- identity:
  `sha256:bd10742249caf9437168b59f119f42834cb313597dc10a4310629be78723a1e7`
- PVC: `ok-images/talos-v1-9-6-ce4c980550dd-11d7cbe34417-amd64`

Re-pin (2026-11-17, Scaleway compatibility build): Image Factory no longer
serves the byte-identical qcow2 pinned on 2026-07-30 (SHA-256
`461d72d30750b9e18cf0656239e0274764b1e391bde5bbc41084a887b8a55ed5`, identity
`sha256:7f5dd4276432f522727a50e604538b6befc0cac51ee2b90d4b1ccbfcac774a2d`,
PVC `ok-images/talos-v1-9-6-ce4c980550dd-461d72d30750-amd64`). Two downloads
from the same URL on 2026-11-17 were identical: HTTP 200, valid QCOW2 v3, same
size, same schematic, different bytes. The values above are the re-pinned
ones; the previous identity remains published on the Hetzner lab and is
unchanged there.

The identity is SHA-256 over:

`talos|version|schematic|architecture|filename|sha256:<artifact digest>`

## Offline gates

1. `make ok130-profile-test`
2. `make ok130-verify-artifact ARTIFACT=<qcow2>`
3. `ok-cluster` OK-130 resolver/render/lifecycle tests
4. existing Talos, provider-neutral, Flatcar, OK-125 and OK-97 regressions
5. secret scan over source, rendered manifests, evidence and Git diff

OK-130 intentionally extends `profiles/kubevirt/profile.yaml` with the pinned
Talos boot-artifact identity. The executable OK-97 baseline hash is re-pinned
to that reviewed profile; its machine configuration, schematic, bare-metal
and edge hashes remain unchanged.

## Management gate

`make ok130-publication-preflight` is read-only. It requires an explicit
kubeconfig and validates the pinned local artifact, `ok-images`,
`ok-storage-block`, CDI upload proxy, and absence of the target PVC.

Publication additionally requires `OK130_APPLY=yes`, a clean pushed source
state, and separate user approval. It creates the PVC with `kubectl create`
and uploads with `virtctl --no-create`; it never patches, deletes or
automatically cleans up a partial publication. A failure after PVC creation is
recorded in `publication-failure.json` with the immutable PVC UID and failure
stage so an operator can inspect it explicitly.

## Runtime acceptance

When separately approved, record the cold acquisition/verification/upload
intervals, PVC UID and CDI phase; then provision a disposable 1+1 Talos
cluster from the previous `v1.9.5` identity and converge it to this `v1.9.6`
identity through the existing replacement/blue-green behavior. Prove that
old Nodes remain until their replacements are Ready, no public image import
occurs, and cleanup removes consumer clones and clone RBAC while preserving
both Golden PVC UIDs and digests.
