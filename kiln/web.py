from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from kiln.agent.loop import plan_intent
from kiln.agent.providers import configured_provider
from kiln.config import get_settings
from kiln.customer.catalog import get_catalog_for_tenant
from kiln.customer.subscriptions import get_tenant_subscriptions, subscribe_tenant
from kiln.customer.workspace import add_team_seat, run_document_analysis, run_simulated_module
from kiln.domain.adapter import (
    discovery_from_flagsmith_reader,
    legacy_policy_to_operational_policy,
    result_to_launch_plan,
)
from kiln.domain.compiler import compile_product
from kiln.domain.registry import load_policy, load_registry
from kiln.domain.schemas import DiffOperation, EligibilitySpec, IntentSpec, LaunchPlanRecord
from kiln.execution.executor import StagedExecutor
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.flagsmith.admin import FlagsmithAdminAdapter

app = FastAPI(title="Kiln — Commercial Launch OS", version="0.1.0")
STATIC_DIR = Path(__file__).resolve().parent / "static"


class PlanPromptBody(BaseModel):
    prompt: str | None = None
    spec: dict[str, Any] | None = None


class ApproveBody(BaseModel):
    confirm_text: str


class SubscribeBody(BaseModel):
    tenant_id: str
    product_id: str


class WorkspaceBody(BaseModel):
    tenant_id: str
    op: str
    text: str = "Kiln automates bounded commercial product launches on Flagsmith."
    member: str = "teammate@acme.in"


def _read_only_admin() -> FlagsmithAdminAdapter:
    s = get_settings()
    token = s.flagsmith_read_token or s.flagsmith_write_token
    return FlagsmithAdminAdapter(api_url=s.flagsmith_api_url, token=token, project_id=s.flagsmith_project_id)


def _planned_ops(product_id: str, country: str, account_type: str, rollout_pct: int) -> list[DiffOperation]:
    slug = product_id.replace("-", "_")
    return [
        DiffOperation(resource_type="feature", action="create", target=f"kiln_{slug}_manifest"),
        DiffOperation(resource_type="feature", action="create", target=f"kiln_{slug}_available", after={"enabled": False}),
        DiffOperation(
            resource_type="segment",
            action="create",
            target=f"kiln_{slug}_eligible",
            after={"country": country, "account_type": account_type, "rollout_pct": rollout_pct},
        ),
        DiffOperation(resource_type="segment_override", action="enable", target=f"kiln_{slug}_available"),
    ]


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/registry")
def api_registry() -> dict[str, Any]:
    s = get_settings()
    reg = load_registry(s.data_dir / "registry.json")
    return {
        "capabilities": [
            {
                "id": cid,
                "flag": cap.flag,
                "dependencies": cap.dependencies,
                "conflicts": cap.conflicts,
                "cost_inr": cap.cost_minor // 100,
            }
            for cid, cap in reg.capabilities.items()
        ]
    }


@app.get("/api/tenants")
def api_tenants() -> list[dict[str, Any]]:
    s = get_settings()
    tenants = json.loads((s.data_dir / "tenants.json").read_text(encoding="utf-8"))
    # Return representative demo tenants from each cohort
    sample_ids = ["in_smb_002", "in_smb_010", "in_smb_001", "us_smb_001", "in_ent_001"]
    by_id = {t["id"]: t for t in tenants}
    return [by_id[tid] for tid in sample_ids if tid in by_id]


@app.post("/api/plan")
def api_plan(body: PlanPromptBody) -> dict[str, Any]:
    s = get_settings()
    reg = load_registry(s.data_dir / "registry.json")
    pol = load_policy(s.data_dir / "policy.json")
    op_pol = legacy_policy_to_operational_policy(json.loads((s.data_dir / "policy.json").read_text(encoding="utf-8")))
    reader = _read_only_admin()
    disc = discovery_from_flagsmith_reader(reader, s.flagsmith_launch_env_id, reg)
    snap_hash = reader.snapshot(s.flagsmith_launch_env_id)["hash"]

    events: list[dict[str, Any]] = []
    if body.spec is not None:
        intent = IntentSpec.model_validate(body.spec)
        result = compile_product(intent, reg, pol, disc, operational_policy=op_pol)
        mode = "PREFERENCE_BUILDER"
    elif body.prompt:
        provider = configured_provider()
        result = plan_intent(body.prompt, reg, pol, disc, provider, events.append)
        mode = "AI_AGENT"
    else:
        raise HTTPException(status_code=400, detail="Provide prompt or spec")

    if not result.manifest:
        return {
            "mode": mode,
            "status": result.status,
            "issues": [i.model_dump() for i in result.issues],
            "events": events,
            "plan": None,
        }

    launch_id = f"lnch_{uuid.uuid4().hex[:8]}"
    m = result.manifest
    ops = _planned_ops(m.product_id, m.spec.eligibility.country, m.spec.eligibility.account_type, m.spec.eligibility.prospect_rollout_pct)
    plan = result_to_launch_plan(
        result,
        launch_id=launch_id,
        before_snapshot_hash=snap_hash,
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
        operations=ops,
        operational_policy=op_pol,
    )
    atomic_write_json(s.state_dir / "launches" / f"{launch_id}.json", plan.model_dump())
    append_audit_event(launch_id, "PLAN_SAVED", {"plan_hash": plan.plan_hash(), "mode": mode})
    full_hash = plan.plan_hash()
    return {
        "mode": mode,
        "status": result.status,
        "issues": [],
        "events": events,
        "launch_id": launch_id,
        "plan_hash": full_hash,
        "approve_phrase": f"APPROVE {full_hash[:8]}",
        "manifest": m.model_dump(mode="json"),
        "operations": [op.model_dump() for op in ops],
    }


@app.post("/api/launches/{launch_id}/approve")
def api_approve(launch_id: str, body: ApproveBody) -> dict[str, Any]:
    s = get_settings()
    plan_path = s.state_dir / "launches" / f"{launch_id}.json"
    if not plan_path.exists():
        raise HTTPException(status_code=404, detail="Launch plan not found")

    plan = LaunchPlanRecord.model_validate_json(plan_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    if now > datetime.fromisoformat(plan.expires_at):
        raise HTTPException(status_code=409, detail="Approval window expired; re-plan required.")

    full_hash = plan.plan_hash()
    expected = f"APPROVE {full_hash[:8]}"
    if body.confirm_text.strip() != expected:
        append_audit_event(launch_id, "APPROVAL_REJECTED", {"reply": body.confirm_text})
        raise HTTPException(status_code=403, detail=f"Confirmation must match '{expected}'")

    approval_record = {
        "launch_id": launch_id,
        "plan_hash": full_hash,
        "manifest_hash": plan.manifest.canonical_hash(),
        "approved_at": now.isoformat(),
        "status": "APPROVED",
    }
    atomic_write_json(s.state_dir / "approvals" / f"{launch_id}.json", approval_record)
    append_audit_event(launch_id, "APPROVAL_GRANTED", approval_record)

    try:
        return StagedExecutor().execute(launch_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/catalog")
def api_catalog(tenant_id: str = Query(...)) -> dict[str, Any]:
    try:
        offers = get_catalog_for_tenant(tenant_id)
        subs = get_tenant_subscriptions(tenant_id)
        return {"tenant_id": tenant_id, "offers": offers, "subscriptions": subs}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/subscribe")
def api_subscribe(body: SubscribeBody) -> dict[str, Any]:
    try:
        return subscribe_tenant(body.tenant_id, body.product_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.post("/api/workspace")
def api_workspace(body: WorkspaceBody) -> dict[str, Any]:
    try:
        if body.op == "document_analysis":
            return run_document_analysis(body.tenant_id, body.text)
        if body.op == "collaboration":
            return add_team_seat(body.tenant_id, body.member)
        return run_simulated_module(body.tenant_id, body.op)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
