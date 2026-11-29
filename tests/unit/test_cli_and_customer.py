from __future__ import annotations

import json
from pathlib import Path
import pytest
from typer.testing import CliRunner

from kiln.cli import app
from kiln.config import get_settings
from kiln.customer.catalog import get_catalog_for_tenant
from kiln.customer.subscriptions import subscribe_tenant
from kiln.customer.workspace import add_team_seat, run_document_analysis, run_simulated_module
from kiln.domain.schemas import EligibilitySpec, LaunchPlanRecord, LaunchState, ProductManifest
from kiln.execution.journal import atomic_write_json


class _MockEval:
    def is_feature_enabled(self, flag_key: str, tenant_id: str, traits: dict) -> bool:
        return traits["country"] == "IN" and traits["account_type"] == "SMB" and tenant_id == "in_smb_001"


@pytest.fixture
def live_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str(Path("data").resolve()))
    get_settings.cache_clear()

    manifest = ProductManifest(
        product_id="business-starter",
        product_name="AI Business Starter",
        price_minor=249900,
        resolved_modules=["basic_chat", "document_analysis", "storage", "collaboration", "auth"],
        excluded_modules=["premium_model"],
        limits={"storage_gb": 10, "team_seats": 2},
        eligibility=EligibilitySpec(country="IN", account_type="SMB", prospect_rollout_pct=10),
        cost_minor=100000,
        margin_bps=5998,
        min_margin_bps=3000,
        environment_id="env_test",
    )
    plan = LaunchPlanRecord(
        launch_id="lnch_live01",
        manifest=manifest,
        operations=[],
        before_snapshot_hash="snap_1",
        policy_hash="pol_1",
        registry_hash="reg_1",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    atomic_write_json(tmp_path / "state" / "launches" / "lnch_live01.json", plan.model_dump())
    atomic_write_json(
        tmp_path / "state" / "status" / "lnch_live01.json",
        {"launch_id": "lnch_live01", "state": LaunchState.LIVE.value, "avail_flag": "kiln_business_starter_available"},
    )
    yield tmp_path
    get_settings.cache_clear()


def test_catalog_subscribe_and_workspace_operations(live_state: Path):
    ev = _MockEval()
    assert len(get_catalog_for_tenant("in_smb_001", evaluator=ev)) == 1
    assert get_catalog_for_tenant("us_smb_001", evaluator=ev) == []

    with pytest.raises(PermissionError):
        subscribe_tenant("us_smb_001", "business-starter", evaluator=ev)

    sub = subscribe_tenant("in_smb_001", "business-starter", evaluator=ev)
    assert sub["status"] == "ACTIVE"

    doc = run_document_analysis("in_smb_001", "Kiln builds verified commercial bundles on Flagsmith.")
    assert doc["word_count"] == 7

    s1 = add_team_seat("in_smb_001", "a@corp.in")
    s2 = add_team_seat("in_smb_001", "b@corp.in")
    assert s2["seats_used"] == 2
    with pytest.raises(PermissionError, match="seat cap"):
        add_team_seat("in_smb_001", "c@corp.in")

    sim = run_simulated_module("in_smb_001", "basic_chat")
    assert sim["simulated"] is True

    with pytest.raises(PermissionError):
        run_simulated_module("in_smb_001", "premium_model")


def test_cli_plan_spec_mode_saves_launch(live_state: Path):
    runner = CliRunner()
    res = runner.invoke(
        app,
        ["plan", "--spec", "examples/hero.json", "--discovery-file", "examples/discovery_fixture.json"],
    )
    assert res.exit_code == 0
    saved = list((live_state / "state" / "launches").glob("lnch_*.json"))
    assert len(saved) >= 2  # fixture + newly planned launch
