# ok-linux Makefile
# Manages Talos Image Factory schematics and profile inspection
#
# Usage:
#   make show PROFILE=kubevirt
#   make build PROFILE=kubevirt
#   make show-all

FACTORY_URL := https://factory.talos.dev

# Default profile if not specified
PROFILE ?= kubevirt

PROFILE_DIR   := profiles/$(PROFILE)
SCHEMATIC_FILE := $(PROFILE_DIR)/schematic.yaml
PROFILE_FILE  := $(PROFILE_DIR)/profile.yaml

# ── Validation ────────────────────────────────────────────────────────────────

.PHONY: check-profile
check-profile:
	@if [ ! -d "$(PROFILE_DIR)" ]; then \
		echo "ERROR: Profile '$(PROFILE)' not found at $(PROFILE_DIR)"; \
		echo "Available profiles:"; \
		ls profiles/; \
		exit 1; \
	fi
	@if [ ! -f "$(SCHEMATIC_FILE)" ]; then \
		echo "ERROR: $(SCHEMATIC_FILE) not found"; \
		exit 1; \
	fi
	@if [ ! -f "$(PROFILE_FILE)" ]; then \
		echo "ERROR: $(PROFILE_FILE) not found"; \
		exit 1; \
	fi

# ── show ──────────────────────────────────────────────────────────────────────

.PHONY: show
show: check-profile ## Show profile summary (make show PROFILE=kubevirt)
	@echo ""
	@echo "┌─────────────────────────────────────────────┐"
	@echo "│  ok-linux Profile: $(PROFILE)"
	@echo "└─────────────────────────────────────────────┘"
	@echo ""
	@echo "Profile file:  $(PROFILE_FILE)"
	@echo "Schematic:     $(SCHEMATIC_FILE)"
	@echo ""
	@echo "── Talos ────────────────────────────────────────"
	@grep "version:" $(PROFILE_FILE)    | head -1 | awk '{printf "  Version:       %s\n", $$2}'
	@grep "schematic_id:" $(PROFILE_FILE) | head -1 | awk '{printf "  Schematic ID:  %s\n", $$2}'
	@grep "image:" $(PROFILE_FILE)      | head -1 | awk '{printf "  Image:         %s\n", $$2}'
	@echo ""
	@echo "── Extensions ───────────────────────────────────"
	@python3 -c "\
import yaml; \
d = yaml.safe_load(open('$(SCHEMATIC_FILE)')); \
exts = d.get('customization', {}).get('systemExtensions', {}).get('officialExtensions', []); \
[print('  -', e) for e in exts] if exts else print('  (none — base image)');"
	@echo ""
	@echo "── Kernel Args ──────────────────────────────────"
	@python3 -c "\
import yaml; \
d = yaml.safe_load(open('$(PROFILE_FILE)')); \
args = d.get('kernel_args', []); \
[print('  -', a) for a in args] if args else print('  (none)');"
	@echo ""

# ── show-all ──────────────────────────────────────────────────────────────────

.PHONY: show-all
show-all: ## Show summary for all profiles
	@for p in profiles/*/; do \
		$(MAKE) show PROFILE=$$(basename $$p) 2>/dev/null || true; \
	done

# ── build ─────────────────────────────────────────────────────────────────────

.PHONY: build
build: check-profile ## Submit schematic to Image Factory and update profile.yaml
	@echo "Submitting schematic for profile '$(PROFILE)'..."
	@echo "Schematic:"
	@cat $(SCHEMATIC_FILE) | grep -v "^#"
	@echo ""

	$(eval SCHEMATIC_ID := $(shell \
		grep -v "^#" $(SCHEMATIC_FILE) | \
		curl -sf -X POST \
			-H "Content-Type: application/yaml" \
			--data-binary @- \
			$(FACTORY_URL)/schematics | \
		python3 -c "import sys,json; print(json.load(sys.stdin)['id'])"))

	@if [ -z "$(SCHEMATIC_ID)" ]; then \
		echo "ERROR: Failed to get schematic ID from Image Factory"; \
		exit 1; \
	fi

	@echo "Schematic ID: $(SCHEMATIC_ID)"

	$(eval TALOS_VERSION := $(shell grep "version:" $(PROFILE_FILE) | head -1 | awk '{print $$2}'))
	$(eval IMAGE_URL := $(FACTORY_URL)/installer/$(SCHEMATIC_ID):$(TALOS_VERSION))

	@echo "Image URL:    $(IMAGE_URL)"
	@echo ""

	@# Update profile.yaml with new schematic_id and image
	@python3 -c "\
import yaml; \
f = '$(PROFILE_FILE)'; \
d = yaml.safe_load(open(f)); \
d['talos']['schematic_id'] = '$(SCHEMATIC_ID)'; \
d['talos']['image'] = '$(IMAGE_URL)'; \
open(f, 'w').write(yaml.dump(d, default_flow_style=False, sort_keys=False));"

	@echo "✓ profile.yaml updated:"
	@echo "    schematic_id: $(SCHEMATIC_ID)"
	@echo "    image:        $(IMAGE_URL)"
	@echo ""
	@echo "Next step: update ok-cluster cluster-config.yaml:"
	@echo "    os:"
	@echo "      schematic_id: $(SCHEMATIC_ID)"

# ── verify ────────────────────────────────────────────────────────────────────

.PHONY: verify
verify: check-profile ## Verify schematic ID matches current schematic.yaml
	@echo "Verifying schematic for profile '$(PROFILE)'..."

	$(eval CURRENT_ID := $(shell grep "schematic_id:" $(PROFILE_FILE) | head -1 | awk '{print $$2}'))
	@if [ -z "$(CURRENT_ID)" ]; then \
		echo "ERROR: No schematic_id found in $(PROFILE_FILE)"; \
		exit 1; \
	fi

	$(eval COMPUTED_ID := $(shell \
		grep -v "^#" $(SCHEMATIC_FILE) | \
		curl -sf -X POST \
			-H "Content-Type: application/yaml" \
			--data-binary @- \
			$(FACTORY_URL)/schematics | \
		python3 -c "import sys,json; print(json.load(sys.stdin)['id'])"))

	@if [ "$(CURRENT_ID)" = "$(COMPUTED_ID)" ]; then \
		echo "✓ Schematic ID verified: $(CURRENT_ID)"; \
	else \
		echo "✗ Mismatch!"; \
		echo "  profile.yaml:  $(CURRENT_ID)"; \
		echo "  factory.talos.dev: $(COMPUTED_ID)"; \
		echo "  Run: make build PROFILE=$(PROFILE)"; \
		exit 1; \
	fi

# ── OK-130 Talos KubeVirt Golden Image ───────────────────────────────────────

.PHONY: ok130-profile-test
ok130-profile-test: ## Validate the pinned Talos KubeVirt artifact identity offline
	@python3 scripts/adoption/OK-130/talos_golden_image.py --profile-test

.PHONY: ok130-verify-artifact
ok130-verify-artifact: ## Verify an acquired qcow2 against the reviewed profile pin
	@test -n "$(ARTIFACT)" || (echo "ERROR: ARTIFACT is required" >&2; exit 2)
	@python3 scripts/adoption/OK-130/talos_golden_image.py \
		--verify-artifact "$(ARTIFACT)"

.PHONY: ok130-publication-preflight
ok130-publication-preflight: ## Read-only Talos Golden-Image publication preflight
	@test -n "$(ARTIFACT)" || (echo "ERROR: ARTIFACT is required" >&2; exit 2)
	@test -n "$(OK130_KUBECONFIG)" || (echo "ERROR: OK130_KUBECONFIG is required" >&2; exit 2)
	@python3 scripts/adoption/OK-130/talos_golden_image.py \
		--preflight \
		--artifact "$(ARTIFACT)" \
		--kubeconfig "$(OK130_KUBECONFIG)"

.PHONY: ok130-publish-kubevirt
ok130-publish-kubevirt: ## Create/upload the Talos Golden PVC once (OK130_APPLY=yes)
	@test -n "$(ARTIFACT)" || (echo "ERROR: ARTIFACT is required" >&2; exit 2)
	@test -n "$(OK130_KUBECONFIG)" || (echo "ERROR: OK130_KUBECONFIG is required" >&2; exit 2)
	@OK130_APPLY="$(OK130_APPLY)" \
		python3 scripts/adoption/OK-130/talos_golden_image.py \
		--publish \
		--artifact "$(ARTIFACT)" \
		--kubeconfig "$(OK130_KUBECONFIG)"

# ── help ──────────────────────────────────────────────────────────────────────

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

# ── OK-97 contract-validation spike (isolated from Talos targets) ───────────

.PHONY: ok97-static
ok97-static: ## Run offline OK-97 contract/profile separation checks
	@OK97_RESULT=docs/spikes/OK-97/.evidence/static.json \
		python3 scripts/spikes/OK-97/validate.py
	@if command -v sha256sum >/dev/null 2>&1; then \
		sha256sum -c docs/spikes/OK-97/talos-baseline.sha256; \
	elif command -v shasum >/dev/null 2>&1; then \
		shasum -a 256 -c docs/spikes/OK-97/talos-baseline.sha256; \
	else \
		echo "ERROR: shasum or sha256sum is required" >&2; \
		exit 2; \
	fi

.PHONY: ok97-tools
ok97-tools: ## Install checksum-verified Butane v0.28.0 for OK-97
	@scripts/spikes/OK-97/install-butane.sh

.PHONY: ok97-render
ok97-render: ok97-tools ## Strictly render the OK-97 Butane fixture twice
	@scripts/spikes/OK-97/render.sh

.PHONY: ok97-evidence
ok97-evidence: ok97-static ok97-render ## Bootstrap tools and run OK-97 evidence
	@echo "Evidence: docs/spikes/OK-97/.evidence/"

.PHONY: ok97-runtime-tools
ok97-runtime-tools: ## Download and verify the pinned Flatcar QEMU image
	@scripts/spikes/OK-97/install-flatcar-qemu.sh

.PHONY: ok97-runtime-qemu
ok97-runtime-qemu: ok97-tools ok97-runtime-tools ## Boot Flatcar locally without SSH
	@scripts/spikes/OK-97/run-qemu.sh

.PHONY: ok97-render-kubevirt
ok97-render-kubevirt: ok97-tools ## Render a no-SSH KubeVirt VM for an existing PVC
	@PVC_NAME="$(PVC_NAME)" NAMESPACE="$(NAMESPACE)" \
		python3 scripts/spikes/OK-97/render-kubevirt.py

.PHONY: ok97-kubevirt-tools
ok97-kubevirt-tools: ## Download and verify the pinned Flatcar KubeVirt image
	@scripts/spikes/OK-97/install-flatcar-kubevirt.sh

.PHONY: ok97-update-tools
ok97-update-tools: ## Download pinned Flatcar source image and offline update payload
	@scripts/spikes/OK-97/install-flatcar-update.sh

.PHONY: ok97-runtime-update
ok97-runtime-update: ok97-tools ok97-update-tools ## Exercise atomic update and rollback
	@scripts/spikes/OK-97/run-update-rollback.sh

.PHONY: ok97-runtime-update-kubevirt
ok97-runtime-update-kubevirt: ok97-tools ok97-update-tools ## Exercise update/rollback on KubeVirt
	@scripts/spikes/OK-97/run-kubevirt-update.sh

# ── OK-125 Flatcar adoption gates (promotion remains fail-closed) ───────────

.PHONY: ok125-static
ok125-static: ## Validate the gated OK-125 Flatcar candidate offline
	@OK125_RESULT=docs/adoption/OK-125/.evidence/static.json \
		python3 scripts/adoption/OK-125/validate.py

.PHONY: ok125-evidence
ok125-evidence: ok125-static ## Aggregate curated gates and decision without promotion
	@python3 scripts/adoption/OK-125/aggregate.py

.PHONY: ok125-update-key
ok125-update-key: ok97-tools ok97-runtime-tools ## Extract Flatcar update key from the signed image
	@scripts/adoption/OK-125/extract-update-key.sh

.PHONY: ok125-tools
ok125-tools: ## Install checksum-pinned artifact verification tools
	@scripts/adoption/OK-125/install-cosign.sh

.PHONY: ok125-artifacts
ok125-artifacts: ## Verify signed Flatcar/Kubernetes inputs (ARCH=amd64|arm64)
	@if [ "$(ARCH)" != "amd64" ] && [ "$(ARCH)" != "arm64" ]; then \
		echo "ERROR: set ARCH=amd64 or ARCH=arm64" >&2; \
		exit 2; \
	fi
	@$(MAKE) --no-print-directory ok125-tools
	@python3 scripts/adoption/OK-125/verify_artifacts.py --arch "$(ARCH)"

.PHONY: ok125-golden-image
ok125-golden-image: ## Build the reproducible amd64 Flatcar/Kubernetes image (Linux root)
	@python3 scripts/adoption/OK-125/build_golden_image.py

.PHONY: ok125-golden-qemu
ok125-golden-qemu: ok97-tools ## Boot and verify the golden image without network/SSH
	@scripts/adoption/OK-125/run_golden_qemu.sh

.PHONY: ok125-publication-preflight
ok125-publication-preflight: ## Validate KubeVirt publication inputs without cluster contact
	@python3 scripts/adoption/OK-125/publication_preflight.py

.PHONY: ok125-publish-kubevirt
ok125-publish-kubevirt: ## Create/upload the KubeVirt golden PVC once (requires OK125_APPLY=yes)
	@python3 scripts/adoption/OK-125/publish_kubevirt.py

.DEFAULT_GOAL := help
