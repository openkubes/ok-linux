# Changelog

All notable changes to ok-linux are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

---

## [v0.3.0] — 2026-08-09

### Added

- Added reviewed Talos KubeVirt provider profiles for the existing
  infrastructure pool, production GPU scheduling, and an isolated
  single-replica GPU development/demo envelope.
- Added profile-owned clone storage, placement, lifecycle, and KubeVirt feature
  requirements consumed by `ok-cluster`.

### Changed

- Scheduling and clone-storage selection now come from named, reviewed
  provider profiles instead of free-form consumer overrides.
- Preserved the verified Talos Golden Image identity while allowing the
  lifecycle consumer to derive profile-specific machine placement and storage.

---

## [v0.2.0] — 2026-08-03

### Added

- Validated and promoted the constrained Flatcar KubeVirt profile, including
  immutable artifact identity, replacement-based lifecycle, and acceptance
  evidence across amd64 and arm64 provider envelopes.
- Added Longhorn-backed Flatcar boot-clone semantics with an exact 50 GiB
  constrained capacity and profile revision 5.
- Added the verified Talos v1.9.6 Golden Image publication and replacement
  contract for KubeVirt.

### Changed

- Bump the constrained Talos KubeVirt profile from v1.9.5 to v1.9.6 while
  preserving schematic `ce4c980550dd…`, and pin the exact verified
  `openstack-amd64.qcow2` digest and immutable Golden-Image identity for the
  OK-130 replacement runtime.

## [v0.1.0] — 2026-06-29

Initial release of ok-linux — the Kubernetes Host OS layer of OpenKubes.

### Added

**Phase 1 — Profiles**
- `profiles/kubevirt/profile.yaml` — Talos v1.9.5 for KubeVirt VMs (QEMU/KVM)
- `profiles/kubevirt/schematic.yaml` — Image Factory schematic with `qemu-guest-agent`
- `profiles/kubevirt/README.md` — target environment, CAPK integration, known constraints
- `profiles/baremetal/profile.yaml` — Talos v1.9.5 for Hetzner AX/EX bare metal
- `profiles/baremetal/schematic.yaml` — base Image Factory schematic
- `profiles/baremetal/README.md` — Hetzner provisioning, network topology, disk paths
- `profiles/edge/profile.yaml` — placeholder for single-node, IoT, ROS2 deployments
- `profiles/edge/README.md` — use cases, open questions, potential extensions
- `CONTRIBUTING.md` — guide for contributing new profiles
- `docs/roadmap.md` — Phase 1–3 roadmap, gpu as first-class profile, role separation

**Phase 2 — Image Factory**
- `Makefile` with `make show/build/verify/show-all PROFILE=` targets
- `make build PROFILE=kubevirt` submits schematic to `factory.talos.dev`, writes ID back to `profile.yaml`
- `make verify PROFILE=kubevirt` checks schematic_id consistency
- Schematic ID `ce4c980...` verified against running `ok1-talos` cluster

### Architecture

ok-linux is the single source of truth for Talos schematic IDs.
[ok-cluster](https://github.com/openkubes/ok-cluster) references profiles via:

```yaml
os:
  distribution: ok-linux
  profile: kubevirt
  schematic_id: ce4c980550dd2ab1b17bbf2b08801c7eb59418eafe8f279833297925d67c7515
```

### Archived

Previous custom kernel/image approach moved to `archive/` (historical reference only).

---

## Upcoming

- GPU-specific profiles (RTX 4000 Ada, first-class profile, OK-49)
- `v1.0.0` — stable profile set, dynamic schematic_id resolution in ok-cluster
