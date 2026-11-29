# KILN — DEV A & DEV B Integration Report

- **Branch:** `dev-a` (base commit `e3713fb`, identical to `origin/dev-b`)
- **Python Environment:** Python 3.13.9 (`.venv`, Python 3.12 unavailable locally; satisfies `pyproject.toml` `requires-python = ">=3.12"`)
- **Budget / External APIs:** Zero cost; offline mocks/fixtures only

---

## 1. Baseline Before Integration

Before modifying any file, conflicting base files (`kiln/domain/schemas.py`, `data/policy.json`, `data/registry.json`, `.gitignore`) were backed up locally, and the existing DEV B offline suite was run on commit `e3713fb`:

- `python -m pytest tests/unit -v`: **7 passed in 0.94s** (4 in `tests/unit/test_execution_safety.py`, 3 in `tests/unit/test_verification_matrix.py`).
- Note: `pip install -e ".[dev]"` dirtied tracked `kiln.egg-info/*` files committed in `e3713fb`; these were restored cleanly with `git checkout -- kiln.egg-info`.

---

## 2. Conflicts Found & Resolutions

### Conflict 1: `kiln/domain/schemas.py`
- **Conflict:** DEV B defined execution models (`LaunchState`, `EligibilitySpec`, `ProductManifest`, `DiffOperation`, `LaunchPlanRecord`) plus a non-strict `IntentSpec` (`limits: dict[str, int]`). DEV A defined strict, frozen intelligence models (`Strict`, `Id`, `Money`, `Bps`, `Limits`, `Eligibility`, `IntentSpec`, `Capability`, `Registry`, `Policy`, `Discovery`, `Manifest`, `Issue`, `Result`) with incompatible `IntentSpec` and `Manifest`/`ProductManifest` shapes.
- **Resolution:**
  - Placed DEV A's strict intelligence models in [`kiln/domain/intelligence_schemas.py`](kiln/domain/intelligence_schemas.py) with zero Pydantic weakening.
  - Preserved all DEV B execution models (`LaunchState`, `EligibilitySpec`, `ProductManifest`, `DiffOperation`, `LaunchPlanRecord`) untouched in [`kiln/domain/schemas.py`](kiln/domain/schemas.py), preserved DEV B's unused draft `IntentSpec` as `ExecutionIntentSpec`, and re-exported all intelligence models from `kiln.domain.schemas`.
  - Implemented explicit, strictly validated adapters in [`kiln/domain/adapter.py`](kiln/domain/adapter.py) (`manifest_to_product_manifest`, `result_to_product_manifest`, `result_to_launch_plan`, `discovery_from_flagsmith_reader`) rejecting non-ready statuses, missing `environment_id`, non-numeric/missing `source_flag_ids`, financial mismatches, or policy violations.

### Conflict 2: `data/registry.json`
- **Conflict:** DEV B's `scripts/seed.py` wrote a JSON list (`id`, `flag_key`, `monthly_cost_inr`, `simulated`) while DEV A required a JSON object (`{"version": "synthetic-v1", "capabilities": {...}}`) with integer paise `cost_minor`.
- **Resolution:**
  - Confirmed all 7 capabilities, flags, dependencies, conflicts, and costs (`monthly_cost_inr * 100 == cost_minor`) were already mathematically identical across both definitions.
  - Stored DEV A's canonical `Registry` JSON in [`data/registry.json`](data/registry.json) without altering any financial values.
  - Added lossless conversion helpers (`legacy_registry_to_canonical`, `canonical_registry_to_legacy`) in [`kiln/domain/adapter.py`](kiln/domain/adapter.py) and legacy list loading support in [`kiln/domain/registry.py`](kiln/domain/registry.py).
  - Kept `scripts/seed.py` untouched and added an automated consistency test in [`tests/test_integration.py`](tests/test_integration.py).

### Conflict 3: `data/policy.json`
- **Conflict:** DEV B defined `policy_version`, `cost_model_version`, `flat_other_cost_minor`, `allowed_currency`, and `max_rollout_pct`; DEV A defined `version`, `other_cost_minor`, and `minimum_margin_bps`.
- **Resolution:**
  - Unified [`data/policy.json`](data/policy.json) to store all 6 constraints (`policy_version: "policy-v1"`, `cost_model_version: "demo-v1"`, `flat_other_cost_minor: 10000`, `allowed_currency: "INR"`, `minimum_margin_bps: 0`, `max_rollout_pct: 100`).
  - Added strict `OperationalPolicy` validation and `operational_policy_to_policy` / `legacy_policy_to_operational_policy` adapters; updated `compile_product()` to also enforce `allowed_currency` and `max_rollout_pct` when `operational_policy` is supplied.

### Conflict 4: `.gitignore`, `evidence/*.json`, and Tracked `kiln.egg-info/`
- **Conflict:** Existing `.gitignore` ignored all `evidence/*.json` files (blocking DEV A's sanitized `evidence/compiler_benchmark.json` and `evidence/hero_spec_result.json`), and `kiln.egg-info/` was already tracked in `e3713fb`.
- **Resolution:**
  - Merged `.gitignore.dev-a` and security exclusions (`.env`, `.env.*`, `!.env.example`, `*.pem`, `*.key`, `.venv/`, `venv/`, `__pycache__/`, `.pytest_cache/`, `*.egg-info/`, `*.gguf`, `*.bin`, `*.safetensors`, `models/`, `.ollama/`, `state/`, `*.db`) into [`.gitignore`](.gitignore).
  - Kept `evidence/*.json` and `evidence/*.jsonl` ignored while explicitly allowlisting only the 4 sanitized DEV A evidence files (`!evidence/compiler_benchmark.json`, `!evidence/hero_spec_result.json`, `!evidence/pytest.txt`, `!evidence/python_version.txt`).
  - Left tracked `kiln.egg-info/*` untouched per constraint; recommend coordinated cleanup (`git rm -r --cached kiln.egg-info`) before merging `dev-a` and `dev-b`.

---

## 3. Verification Summary

All offline tests and benchmarks passed after the final edit:
- `pytest tests/unit -v`: **7 passed** (DEV B baseline preserved)
- `pytest tests/test_dev_a.py -v`: **27 passed** (DEV A intelligence engine)
- `pytest tests/test_integration.py -v`: **8 passed** (integration & adapter contracts, simulated offline Flagsmith)
- `python -m scripts.benchmark`: **2286 cases, 904 accepted, 1382 rejected, 0 oracle mismatches**
- `python -m scripts.plan_dev_a` on `hero.json` (`READY_FOR_APPROVAL`, exit `0`), `conflict.json` (`UNSAT`, exit `2`), `margin_fail.json` (`UNSAT`, exit `2`).
