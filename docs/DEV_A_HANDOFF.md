# KILN — DEV A Integration Contract & Handoff

**Scope:** Read-only intelligence, schema validation, dependency/conflict compilation, financial margin enforcement, and bounded planner package. DEV B owns live Flagsmith I/O, exact diff generation, operator approval, staged execution, 400-tenant SDK verification, and undo containment.

---

## 1. Shared Schema Structure

- [`kiln/domain/intelligence_schemas.py`](../kiln/domain/intelligence_schemas.py): Holds DEV A's strict, frozen, closed (`extra="forbid"`, `strict=True`) intelligence models:
  - `Id`, `Money`, `Bps`, `Strict`
  - `Limits`, `Eligibility`, `IntentSpec`
  - `Capability`, `Registry`, `LegacyCapabilityRecord`
  - `Policy`, `OperationalPolicy`
  - `Discovery`, `Manifest`, `Issue`, `Result`
- [`kiln/domain/schemas.py`](../kiln/domain/schemas.py): Preserves all DEV B execution models untouched (`LaunchState`, `EligibilitySpec`, `ProductManifest`, `DiffOperation`, `LaunchPlanRecord`), preserves DEV B's original draft `IntentSpec` shape as `ExecutionIntentSpec`, and re-exports the strict intelligence models so existing imports from `kiln.domain.schemas` continue to work without aliasing incompatible classes.

---

## 2. Canonical Registry and Policy Formats

- **Capability Registry ([`data/registry.json`](../data/registry.json)):** Canonical object format (`{"version": "synthetic-v1", "capabilities": {...}}`) with integer paise `cost_minor` (`35000` paise = `350` INR). Legacy seed-script list format (`scripts/seed.py`'s `REGISTRY`) is converted deterministically via `legacy_registry_to_canonical` and `canonical_registry_to_legacy` without altering financial assumptions. Fixed synthetic usage tiers (`storage`: `storage_gb == 10`, `collaboration`: `team_seats == 5`) are documented in `SUPPORTED_CAPABILITY_LIMITS`.
- **Policy Configuration ([`data/policy.json`](../data/policy.json)):** Unified `OperationalPolicy` JSON preserving all constraints from both implementations:
  - `policy_version`: `"policy-v1"`
  - `cost_model_version`: `"demo-v1"`
  - `flat_other_cost_minor`: `10000`
  - `allowed_currency`: `"INR"`
  - `minimum_margin_bps`: `0`
  - `max_rollout_pct`: `100`
  `load_policy()` explicitly maps `OperationalPolicy` to DEV A's strict `Policy(version=policy_version, other_cost_minor=flat_other_cost_minor, minimum_margin_bps=minimum_margin_bps)`.

---

## 3. Adapter Function Signatures ([`kiln/domain/adapter.py`](../kiln/domain/adapter.py))

```python
def manifest_to_product_manifest(
    manifest: Manifest,
    *,
    operational_policy: OperationalPolicy | None = None,
) -> ProductManifest: ...

def result_to_product_manifest(
    result: Result,
    *,
    operational_policy: OperationalPolicy | None = None,
) -> ProductManifest: ...

def result_to_launch_plan(
    result: Result,
    *,
    launch_id: str,
    before_snapshot_hash: str,
    expires_at: str,
    operations: list[DiffOperation] | None = None,
    operational_policy: OperationalPolicy | None = None,
) -> LaunchPlanRecord: ...

def discovery_from_flagsmith_reader(
    reader: FlagsmithFeatureReader,
    environment_id: str,
    registry: Registry,
) -> Discovery: ...

def legacy_registry_to_canonical(
    records: list[dict[str, Any]],
    *,
    version: str = "synthetic-v1",
) -> Registry: ...

def canonical_registry_to_legacy(
    registry: Registry,
    *,
    simulated_flags: dict[str, bool] | None = None,
) -> list[dict[str, Any]]: ...

def operational_policy_to_policy(op: OperationalPolicy) -> Policy: ...

def legacy_policy_to_operational_policy(
    raw: dict[str, Any],
    *,
    minimum_margin_bps: int = 0,
) -> OperationalPolicy: ...
```

---

## 4. Example Intelligence-to-Execution Handoff

```python
from datetime import datetime, timedelta, timezone
from kiln.domain.adapter import discovery_from_flagsmith_reader, result_to_launch_plan
from kiln.domain.compiler import compile_product
from kiln.domain.registry import load_operational_policy, load_policy, load_registry
from kiln.domain.schemas import IntentSpec
from kiln.flagsmith.admin import FlagsmithAdminAdapter

registry = load_registry("data/registry.json")
policy = load_policy("data/policy.json")
op_policy = load_operational_policy("data/policy.json")

admin = FlagsmithAdminAdapter()  # DEV B Flagsmith reader/admin
live = discovery_from_flagsmith_reader(admin, environment_id="actual-env-id", registry=registry)
result = compile_product(validated_intent_spec, registry, policy, live, operational_policy=op_policy)

# Rejects UNSAT / NEEDS_INPUT / REJECTED; builds unapproved LaunchPlanRecord only for READY_FOR_APPROVAL.
snap_hash = admin.snapshot("actual-env-id")["hash"]
plan = result_to_launch_plan(
    result,
    launch_id="lnch_001",
    before_snapshot_hash=snap_hash,
    expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
    operational_policy=op_policy,
)
# DEV B still owns saving state/launches/<id>.json, running approve_plan_interactive(), and StagedExecutor.execute().
```

---

## 5. Changed Assumptions & Validation Rules

1. **`policy_version` Alignment:** `Policy.version` now maps from `OperationalPolicy.policy_version` (`"policy-v1"`) instead of `"demo-v1"`, matching DEV B's `ProductManifest.policy_version`.
2. **Strict `source_flag_ids` Conversion:** DEV A normalizes Flagsmith IDs to strings (`dict[Id, str]`), while DEV B's `ProductManifest.source_flag_ids` requires `dict[str, int]`. The adapter strictly parses positive ASCII integer strings and raises `ValueError` on missing or non-numeric IDs rather than inventing defaults.
3. **Read-Only Intelligence Boundary:** `discovery_from_flagsmith_reader()` calls only `list_features()`. No writes occur outside DEV B's `approve_plan_interactive()` -> `StagedExecutor.execute()` gate.
4. **LLM Configuration:** Gemini remains opt-in (`GEMINI_ENABLED=true` and `GEMINI_FREE_ONLY_CONFIRMED=true` with verified free-tier model only); local Ollama (`qwen3:4b`) is the fallback. No automatic paid API calls occur.

---

## 6. Actual Offline Test & Benchmark Results (Python 3.13.9)

- **DEV B unit tests (`pytest tests/unit`):** 7 passed (simulated/mocked Flagsmith API & SDK evaluator).
- **DEV A unit tests (`pytest tests/test_dev_a.py`):** 27 passed (offline compiler, strict schema validation, mocked agent loop).
- **Integration tests (`pytest tests/test_integration.py`):** 8 passed (schema/adapter parity, invalid-config & non-ready status rejection, strict failure on missing/non-numeric data, mandatory approval gate, simulated Flagsmith end-to-end execution + undo, seed/policy consistency).
- **Compiler benchmark (`python -m scripts.benchmark`):** `2286` cases (`904` accepted, `1382` rejected, `0` oracle mismatches).
- **Example specs (`python -m scripts.plan_dev_a --spec ... --discovery examples/discovery_fixture.json`):**
  - `examples/hero.json`: `READY_FOR_APPROVAL`, `cost_minor=100000`, `contribution_minor=149900`, `margin_bps=5998`, exit `0`.
  - `examples/conflict.json`: `UNSAT` (`EXCLUDED_DEPENDENCY`), exit `2`.
  - `examples/margin_fail.json`: `UNSAT` (`MARGIN`), exit `2`.

---

## 7. Remaining Integration Limitations

- **Live Flagsmith, Live Gemini, and Live Ollama:** Not executed during this offline integration (zero-cost constraint and local fixture scope). Live `FlagsmithAdminAdapter`, Gemini REST free-tier model compatibility, and Ollama `qwen3:4b` end-to-end runs remain to be verified against live environments when configured.
- **DEV B `scripts/seed.py` File Overwrite:** Running `python scripts/seed.py` overwrites `data/registry.json` and `data/policy.json` with DEV B's legacy schemas. `load_registry()` and `load_policy()` handle legacy `registry.json` lists and `OperationalPolicy` JSON, though running `seed.py` without `minimum_margin_bps` in `policy.json` will leave `POLICY` without `minimum_margin_bps` until `seed.py` is unified on `dev-b`.
- **CLI Integration (`kiln/cli.py`):** DEV B's Typer/Rich CLI entrypoint referenced in `pyproject.toml` (`kiln = "kiln.cli:app"`) is not yet present on `dev-a` / `e3713fb`.
- **Tracked `kiln.egg-info/`:** Generated `kiln.egg-info/*` files were already tracked in base commit `e3713fb` and preserved untouched; coordinate removing them via `git rm -r --cached kiln.egg-info` during branch integration.
