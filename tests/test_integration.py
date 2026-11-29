from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from kiln.config import get_settings
from kiln.domain.adapter import (
    canonical_registry_to_legacy,
    discovery_from_flagsmith_reader,
    legacy_policy_to_operational_policy,
    legacy_registry_to_canonical,
    manifest_to_product_manifest,
    operational_policy_to_policy,
    result_to_launch_plan,
    result_to_product_manifest,
)
from kiln.domain.compiler import compile_product
from kiln.domain.registry import load_operational_policy, load_policy, load_registry
from kiln.domain.schemas import (
    Discovery,
    IntentSpec,
    LaunchPlanRecord,
    LaunchState,
    ProductManifest,
)
from kiln.execution.executor import StagedExecutor
from kiln.execution.journal import atomic_write_json
from kiln.execution.undo import disable_offering
from kiln.flagsmith.admin import FlagsmithAdminAdapter
from scripts import seed
from tests.unit.test_execution_safety import _FakeFlagsmithAPI

ROOT = Path(__file__).resolve().parents[1]


def _read_example(name: str) -> dict:
    return json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))


@pytest.fixture
def isolated_execution_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FLAGSMITH_PROJECT_ID", "56839")
    monkeypatch.setenv("FLAGSMITH_LAUNCH_ENV_ID", "offline-fixture")
    monkeypatch.setenv("FLAGSMITH_WRITE_TOKEN", "test_token")
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str((ROOT / "data").resolve()))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_hero_manifest_converts_to_valid_product_manifest():
    registry = load_registry(ROOT / "data" / "registry.json")
    policy = load_policy(ROOT / "data" / "policy.json")
    op_policy = load_operational_policy(ROOT / "data" / "policy.json")
    discovery = Discovery.model_validate(_read_example("discovery_fixture.json"))
    spec = IntentSpec.model_validate(_read_example("hero.json"))

    result = compile_product(spec, registry, policy, discovery, operational_policy=op_policy)
    assert result.status == "READY_FOR_APPROVAL"
    assert result.manifest is not None

    pm = result_to_product_manifest(result, operational_policy=op_policy)
    assert isinstance(pm, ProductManifest)
    assert pm.product_id == result.manifest.product_id
    assert pm.product_name == spec.product_name

    # Financial parity
    assert pm.price_minor == spec.price_minor == 249900
    assert pm.currency == spec.currency == "INR"
    assert pm.interval == spec.interval == "month"
    assert pm.cost_minor == result.manifest.cost_minor == 100000
    assert pm.price_minor - pm.cost_minor == result.manifest.contribution_minor == 149900
    assert pm.margin_bps == result.manifest.margin_bps == 5998
    assert pm.min_margin_bps == spec.min_margin_bps == 3000

    # Eligibility and rollout parity
    assert pm.eligibility.country == spec.eligibility.country == "IN"
    assert pm.eligibility.account_type == spec.eligibility.account_type == "SMB"
    assert pm.eligibility.prospect_rollout_pct == spec.eligibility.prospect_rollout_pct == 10

    # Limits and capability parity
    assert pm.limits == {"storage_gb": 10, "team_seats": 5}
    assert set(spec.required_modules).issubset(pm.resolved_modules)
    assert pm.resolved_modules == list(result.manifest.resolved_modules)
    assert pm.excluded_modules == list(spec.excluded_modules) == ["premium_model"]
    assert set(pm.resolved_modules).isdisjoint(pm.excluded_modules)

    # Version & flag ID parity
    assert pm.policy_version == op_policy.policy_version == "policy-v1"
    assert pm.cost_model_version == registry.version == "synthetic-v1"
    assert pm.environment_id == "offline-fixture"
    assert pm.source_flag_ids == {"auth": 5, "basic_chat": 1, "collaboration": 4, "document_analysis": 2, "storage": 3}


@pytest.mark.parametrize("example_name", ["conflict.json", "margin_fail.json"])
def test_invalid_dev_a_configs_cannot_reach_launch_preparation(example_name: str):
    registry = load_registry(ROOT / "data" / "registry.json")
    policy = load_policy(ROOT / "data" / "policy.json")
    op_policy = load_operational_policy(ROOT / "data" / "policy.json")
    discovery = Discovery.model_validate(_read_example("discovery_fixture.json"))
    spec = IntentSpec.model_validate(_read_example(example_name))

    result = compile_product(spec, registry, policy, discovery, operational_policy=op_policy)
    assert result.status == "UNSAT"
    assert result.manifest is None

    with pytest.raises(ValueError, match="Cannot prepare launch from Result with status='UNSAT'"):
        result_to_product_manifest(result, operational_policy=op_policy)

    with pytest.raises(ValueError, match="Cannot prepare launch from Result with status='UNSAT'"):
        result_to_launch_plan(
            result,
            launch_id="lnch_blocked",
            before_snapshot_hash="snap_hash",
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
        )


@pytest.mark.parametrize("status", ["NEEDS_INPUT", "REJECTED"])
def test_non_ready_statuses_cannot_reach_launch_preparation(status: str):
    from kiln.domain.schemas import Issue, Result

    non_ready = Result(status=status, issues=[Issue(code="CLARIFICATION", message="Need input")])
    with pytest.raises(ValueError, match=f"status={status!r}"):
        result_to_product_manifest(non_ready)


def test_adapter_rejects_missing_or_incompatible_information():
    registry = load_registry(ROOT / "data" / "registry.json")
    policy = load_policy(ROOT / "data" / "policy.json")
    op_policy = load_operational_policy(ROOT / "data" / "policy.json")
    discovery = Discovery.model_validate(_read_example("discovery_fixture.json"))
    spec = IntentSpec.model_validate(_read_example("hero.json"))

    result = compile_product(spec, registry, policy, discovery, operational_policy=op_policy)
    assert result.manifest is not None

    # Non-numeric Flagsmith feature ID cannot be silently defaulted to 0
    bad_flags = result.manifest.model_copy(
        update={"source_flag_ids": {**result.manifest.source_flag_ids, "auth": "non-numeric-id"}}
    )
    with pytest.raises(ValueError, match="non-numeric"):
        manifest_to_product_manifest(bad_flags)

    # Missing resolved capability flag ID is rejected
    missing_flag = result.manifest.model_copy(
        update={"source_flag_ids": {k: v for k, v in result.manifest.source_flag_ids.items() if k != "auth"}}
    )
    with pytest.raises(ValueError, match="missing resolved modules"):
        manifest_to_product_manifest(missing_flag)

    # Rollout exceeding operational policy max_rollout_pct is rejected
    strict_rollout = op_policy.model_copy(update={"max_rollout_pct": 5})
    with pytest.raises(ValueError, match="exceeds policy max"):
        manifest_to_product_manifest(result.manifest, operational_policy=strict_rollout)

    # Empty launch_id or snapshot hash is rejected
    with pytest.raises(ValueError, match="launch_id"):
        result_to_launch_plan(
            result,
            launch_id="  ",
            before_snapshot_hash="snap_1",
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
        )


def test_simulated_end_to_end_pipeline_requires_approval_and_executes(
    isolated_execution_env: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Simulated offline pipeline: read-only discovery -> DEV A compiler -> adapter -> DEV B executor."""
    registry = load_registry(ROOT / "data" / "registry.json")
    policy = load_policy(ROOT / "data" / "policy.json")
    op_policy = load_operational_policy(ROOT / "data" / "policy.json")
    spec = IntentSpec.model_validate(_read_example("hero.json"))

    api = _FakeFlagsmithAPI()
    for cap in registry.capabilities.values():
        api.features.append({"id": int(_read_example("discovery_fixture.json")["flag_ids"][cap.flag]), "name": cap.flag, "default_enabled": True})
    admin = FlagsmithAdminAdapter(transport=httpx.MockTransport(api.handler))

    # 1. Read-only discovery through DEV B reader
    api.calls.clear()
    discovery = discovery_from_flagsmith_reader(admin, "offline-fixture", registry)
    assert all(method == "GET" for method, _ in api.calls)

    # 2. Intelligence compilation
    result = compile_product(spec, registry, policy, discovery, operational_policy=op_policy)
    assert result.status == "READY_FOR_APPROVAL"

    # 3. Adapter builds unapproved LaunchPlanRecord
    snap_hash = admin.snapshot("offline-fixture")["hash"]
    launch_id = "lnch_integrated_hero"
    plan = result_to_launch_plan(
        result,
        launch_id=launch_id,
        before_snapshot_hash=snap_hash,
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
        operational_policy=op_policy,
    )
    assert isinstance(plan, LaunchPlanRecord)
    atomic_write_json(isolated_execution_env / "state" / "launches" / f"{launch_id}.json", plan.model_dump())

    # 4. Approval remains mandatory — executor blocks writes without approval
    api.calls.clear()
    with pytest.raises(RuntimeError, match="Missing approval"):
        StagedExecutor(admin=admin).execute(launch_id)
    assert api.calls == []

    # 5. Simulate explicit operator approval, execute, and verify undo
    atomic_write_json(
        isolated_execution_env / "state" / "approvals" / f"{launch_id}.json",
        {"plan_hash": plan.plan_hash(), "status": "APPROVED"},
    )
    monkeypatch.setattr(
        "kiln.execution.executor.run_verification_matrix",
        lambda flag_key: {
            "flag_key": flag_key,
            "total_tenants": 400,
            "eligible_exposed": 20,
            "wrong_country_exposed": 0,
            "wrong_account_type_exposed": 0,
            "passed": True,
        },
    )
    status = StagedExecutor(admin=admin).execute(launch_id)
    assert status["state"] == LaunchState.LIVE.value

    undo_res = disable_offering(launch_id, admin=admin)
    assert undo_res["enabled"] is False


def test_registry_and_policy_consistency_with_seed_script():
    """Verify canonical registry/policy files match DEV B seed definitions losslessly."""
    canonical_reg = load_registry(ROOT / "data" / "registry.json")
    converted_legacy = canonical_registry_to_legacy(canonical_reg)
    seed_by_id = {entry["id"]: entry for entry in seed.REGISTRY}
    converted_by_id = {entry["id"]: entry for entry in converted_legacy}
    assert converted_by_id == seed_by_id

    roundtrip_reg = legacy_registry_to_canonical(seed.REGISTRY, version=canonical_reg.version)
    assert roundtrip_reg == canonical_reg

    op_policy = load_operational_policy(ROOT / "data" / "policy.json")
    seed_op_policy = legacy_policy_to_operational_policy(seed.POLICY, minimum_margin_bps=op_policy.minimum_margin_bps)
    assert seed_op_policy == op_policy
    assert operational_policy_to_policy(op_policy) == load_policy(ROOT / "data" / "policy.json")
