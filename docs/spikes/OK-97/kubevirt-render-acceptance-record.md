# OK-97 KubeVirt render acceptance record

**Date:** 2026-07-28
**Result:** PASS (render only)
**Runtime status:** NOT TESTED — current context `k3s-ansible` has no KubeVirt/CDI APIs

## Command

```sh
make ok97-render-kubevirt \
  PVC_NAME=flatcar-4593-2-4-amd64-golden \
  NAMESPACE=ok97-contract-spike
```

## Enforced invariants

- The VM has `runStrategy: Manual`; rendering cannot start a workload.
- The root disk references an existing platform-owned PVC.
- The manifest contains no `dataVolumeTemplates` or public image URL.
- `autoattachPodInterface: false` and the absence of interfaces/networks remove
  guest network and SSH transport from this evidence profile.
- Ignition is delivered through `cloudInitConfigDrive`.
- Ignition contains no SSH authorized key or password hash.
- The embedded Ignition is byte-identical to the QEMU runtime input.

## Result

```json
{
  "suite": "OK-97-render-kubevirt",
  "status": "PASS",
  "namespace": "ok97-contract-spike",
  "pvc_name": "flatcar-4593-2-4-amd64-golden",
  "pod_network_attached": false,
  "ssh_credentials_present": false
}
```

This record closes only the manifest-shape and provider-overlay portion of E6.
Server-side schema validation, VM start, serial evidence, and deletion still require
an explicitly selected disposable KubeVirt/CDI environment.
