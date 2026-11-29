"""Tests for launch receipt generator."""
from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from kiln.config import get_settings
from kiln.domain.schemas import DiffOperation, EligibilitySpec, LaunchPlanRecord, LaunchState, ProductManifest
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.receipt import generate_receipt_content, redact_secrets_or_fail, write_receipt


def _make_fixture_plan(launch_id: str, env_id: str = "offline-fixture") -> LaunchPlanRecord:
    manifest = ProductManifest(
        product_id="business-starter",
        product_name="AI Business Starter",
        price_minor=249900,
        currency="INR",
        interval="month",
        resolved_modules=["basic_chat", "document_analysis", "storage", "collaboration", "auth"],
        excluded_modules=["premium_model"],
        limits={"storage_gb": 10, "team_seats": 5},
        eligibility=EligibilitySpec(country="IN", account_type="SMB", prospect_rollout_pct=10),
        cost_minor=100000,
        margin_bps=5998,
        min_margin_bps=3000,
        policy_version="policy-v1",
        cost_model_version="synthetic-v1",
        source_flag_ids={"basic_chat": 1, "document_analysis": 2, "storage": 3, "collaboration": 4, "auth": 5},
        environment_id=env_id,
    )
    ops = [
        DiffOperation(resource_type="feature", action="create", target="kiln_business_starter_manifest"),
        DiffOperation(resource_type="feature", action="create", target="kiln_business_starter_available", after={"enabled": False}),
        DiffOperation(
            resource_type="segment",
            action="create",
            target="kiln_business_starter_eligible",
            after={"country": "IN", "account_type": "SMB", "rollout_pct": 10},
        ),
        DiffOperation(resource_type="segment_override", action="enable", target="kiln_business_starter_available"),
    ]
    return LaunchPlanRecord(
        launch_id=launch_id,
        manifest=manifest,
        operations=ops,
        before_snapshot_hash="offline_fixture_snapshot_hash_123",
        policy_hash="pol_hash_abc",
        registry_hash="reg_hash_xyz",
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
    )


@pytest.fixture
def isolated_receipt_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str(Path("data").resolve()))
    monkeypatch.setenv("FLAGSMITH_WRITE_TOKEN", "super_secret_write_token_123")
    monkeypatch.setenv("GEMINI_API_KEY", "super_secret_gemini_key_456")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_golden_file_launch_receipt(isolated_receipt_env: Path):
    """Test full receipt generation against expected golden structure."""
    launch_id = "lnch_golden_001"
    plan = _make_fixture_plan(launch_id)
    state_dir = isolated_receipt_env / "state"
    evidence_dir = isolated_receipt_env / "evidence"

    # Write plan, approval, status, and audit
    atomic_write_json(state_dir / "launches" / f"{launch_id}.json", plan.model_dump())
    atomic_write_json(
        state_dir / "approvals" / f"{launch_id}.json",
        {
            "launch_id": launch_id,
            "plan_hash": plan.plan_hash(),
            "approved_at": "2026-11-29T10:00:00Z",
            "approved_by": "Operator (terminal)",
            "confirmation_method": f"APPROVE {plan.plan_hash()[:8]}",
            "status": "APPROVED",
        },
    )
    matrix_res = {
        "flag_key": "kiln_business_starter_available",
        "total_tenants": 400,
        "eligible_exposed": 20,
        "wrong_country_exposed": 0,
        "wrong_account_type_exposed": 0,
        "passed": True,
    }
    atomic_write_json(
        state_dir / "status" / f"{launch_id}.json",
        {
            "launch_id": launch_id,
            "state": "LIVE",
            "avail_flag": "kiln_business_starter_available",
            "matrix": matrix_res,
        },
    )
    append_audit_event(launch_id, "PLAN_SAVED", {"plan_hash": plan.plan_hash(), "provider": "hero.json fixture"})
    append_audit_event(launch_id, "STEP_MANIFEST_WRITTEN", {"feature": "kiln_business_starter_manifest", "id": 100})
    append_audit_event(launch_id, "STEP_AVAIL_OFF", {"feature": "kiln_business_starter_available", "id": 101})
    append_audit_event(launch_id, "STEP_SEGMENT_OVERRIDE_OFF", {"segment": "kiln_business_starter_eligible", "id": 102})
    append_audit_event(launch_id, "LIVE", {"launch_id": launch_id, "state": "LIVE"})

    out_dir = isolated_receipt_env / "receipts"
    path = write_receipt(launch_id, output_dir=out_dir, state_dir=state_dir, evidence_dir=evidence_dir)

    assert path.exists()
    content = path.read_text(encoding="utf-8")

    # Truthful verifications
    assert f"Launch ID**: `{launch_id}`" in content
    assert "AI Business Starter (`business-starter`)" in content
    assert "Final State**: `LIVE`" in content
    assert "Offline Stand-in" in content
    assert "Intelligence Provider**: hero.json fixture" in content
    assert f"Plan SHA-256 Hash**: `{plan.plan_hash()}`" in content
    assert "Before Snapshot Hash**: `offline_fixture_snapshot_hash_123`" in content
    assert "Price**: ₹2,499.00 (249,900 paise) / month" in content
    assert "COGS (Cost)**: ₹1,000.00 (100,000 paise) / month" in content
    assert "Margin**: 59.98% (5998 bps)" in content
    assert "Financial Status**: **PASS**" in content
    assert "Eligible IN SMB Prospects | 200 | 8..32 | 20 | PASS" in content
    assert "DISCLOSURE" in content


def test_missing_fields_report_not_recorded_cleanly(isolated_receipt_env: Path):
    """When status, approval, or provider data were never written, print 'not recorded' without crashing."""
    launch_id = "lnch_minimal_unapproved"
    plan = _make_fixture_plan(launch_id, env_id="")
    state_dir = isolated_receipt_env / "state"
    evidence_dir = isolated_receipt_env / "evidence"

    # Only write plan, NO approval, NO status, NO audit log
    atomic_write_json(state_dir / "launches" / f"{launch_id}.json", plan.model_dump())

    out_dir = isolated_receipt_env / "receipts"
    path = write_receipt(launch_id, output_dir=out_dir, state_dir=state_dir, evidence_dir=evidence_dir)

    assert path.exists()
    content = path.read_text(encoding="utf-8")

    assert "Final State**: `READY_FOR_APPROVAL`" in content
    assert "Intelligence Provider**: not recorded" in content
    assert "Approved By**: not recorded" in content
    assert "Approved At**: `not recorded`" in content
    assert "Confirmation Method**: `not recorded`" in content
    assert "| Synthetic Tenant Matrix | not recorded | not recorded | not recorded | not recorded |" in content
    assert "Undo Status**: None (Offering remains active)" in content


def test_redaction_blocks_receipt_writing_on_secret_leak(isolated_receipt_env: Path):
    """If a secret token or key somehow appears in the content, writing must fail with ValueError."""
    # Test redaction function directly
    with pytest.raises(ValueError, match="Security Redaction Violation"):
        redact_secrets_or_fail(
            "Here is the text with a leaked token: super_secret_write_token_123 inside.",
            ["super_secret_write_token_123"],
        )

    # Safe text passes
    redact_secrets_or_fail("Here is clean text with zero leaked credentials.", ["super_secret_write_token_123"])


def test_receipt_command_makes_no_network_calls(isolated_receipt_env: Path, monkeypatch: pytest.MonkeyPatch):
    """Block socket connections to guarantee zero network traffic."""
    def _blocked_connect(*args, **kwargs):
        raise RuntimeError("Network call attempted during offline receipt generation!")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)

    launch_id = "lnch_network_test"
    plan = _make_fixture_plan(launch_id)
    state_dir = isolated_receipt_env / "state"
    evidence_dir = isolated_receipt_env / "evidence"
    atomic_write_json(state_dir / "launches" / f"{launch_id}.json", plan.model_dump())

    # Must complete cleanly with socket.socket.connect blocked
    out_path = write_receipt(launch_id, output_dir=isolated_receipt_env / "receipts", state_dir=state_dir, evidence_dir=evidence_dir)
    assert out_path.exists()
