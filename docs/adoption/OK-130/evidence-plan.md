# OK-130 Talos Golden-Image evidence plan

## Boundary

`ok-linux` owns the Talos profile, schematic, boot-artifact digest and
platform-owned publication identity. `ok-cluster` owns KubeVirt consumer
rendering, least-privilege clone authorization and cluster cleanup. Shared OS
contract semantics and Flatcar-specific profile semantics are unchanged.

## Pinned source

- Talos: `v1.9.5`
- schematic:
  `ce4c980550dd2ab1b17bbf2b08801c7eb59418eafe8f279833297925d67c7515`
- architecture: `amd64`
- asset: `openstack-amd64.qcow2`
- bytes: `98844672`
- SHA-256:
  `9bb07c3a585745dd888f6f30f3c5df9c69bf6752171a3058f84ad2ed11dec4f7`
- identity:
  `sha256:62a75f2e872a386ee70fe27158b6e235515d7c0a73f28ce8d95a8547236f1495`
- PVC: `ok-images/talos-v1-9-5-ce4c980550dd-9bb07c3a5857-amd64`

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

Runtime work is not authorized by the implementation GO. When separately
approved, record the cold acquisition/verification/upload intervals, PVC UID
and CDI phase; then provision two disposable 1+1 Talos clusters from the same
PVC and prove that the second warm run performs no public image import.
Cleanup must remove consumer clones and clone RBAC while preserving the
Golden PVC UID and digest.
