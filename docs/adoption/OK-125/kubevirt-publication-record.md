# OK-125 KubeVirt golden-image publication record

**Status:** PASS — platform-owned image published; runtime adoption gates remain
open

**Completed:** 2026-07-29T13:15:16Z

**Source commit:** `ffcd8af60e7fe7370265522534cee68bfab7d009`

## Published identity

- provider: `kubevirt`
- management cluster: `ok-infra` via an explicit kubeconfig
- namespace: `ok-images`
- PVC: `flatcar-stable-4593-2-4-amd64-kubevirt`
- PVC UID: `8e2a4094-3ef1-437f-b4e1-b9b2fb511119`
- namespace UID: `e16c2481-ad2e-494e-9106-8eddbaabfc5d`
- storage: `ok-storage-block`, `15Gi`, `Filesystem`, `ReadWriteOnce`
- image digest:
  `sha256:49b72cf26d27d4747d6252c64582f17fdbd7d629993beebbcf997794333a978a`
- composition digest:
  `sha256:7138a08b5180807cffbde6b765753bbf8398842bdcb837d2918e5eb2dd9cb513`

The create-only publisher required the namespace and PVC to be absent. It
created both resources, uploaded through CDI `v1.65.0`, and observed the PVC
`Bound` with CDI upload phase `Succeeded`. It did not apply, patch, overwrite,
delete, or automatically clean up a Kubernetes object.

## Evidence boundary

This record proves only that the reproducible, digest-pinned amd64 golden image
is available from platform-owned KubeVirt storage. It does not prove Kubernetes
bootstrap, Node readiness, provider-scoped bootstrap Secret ownership, Day-2
replacement, ARM64 runtime behavior, or upstream support acceptance.

The gate states therefore remain:

- G1 Kubernetes bootstrap to Node Ready: `NOT_TESTED`
- G2 Day-2 node replacement: `NOT_TESTED`
- G3 provider-scoped bootstrap Secret injection: `NOT_TESTED`
- G4 representative ARM64 boot/update/rollback: `NOT_TESTED`
- G5 Flatcar-on-KubeVirt support decision: `NOT_DECIDED`

No secret value, bootstrap payload, kubeconfig content, or secret-content digest
is recorded here.
