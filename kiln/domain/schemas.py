from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from kiln.domain.intelligence_schemas import (
    Bps,
    Capability,
    Discovery,
    Eligibility,
    Id,
    IntentSpec,
    Issue,
    LegacyCapabilityRecord,
    Limits,
    Manifest,
    Money,
    OperationalPolicy,
    Policy,
    Registry,
    Result,
    Strict,
)


class LaunchState(str, Enum):
    RECEIVED = "RECEIVED"
    DISCOVERING = "DISCOVERING"
    COMPOSING = "COMPOSING"
    VALIDATING = "VALIDATING"
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    APPLYING = "APPLYING"
    VERIFYING = "VERIFYING"
    LIVE = "LIVE"
    NEEDS_INPUT = "NEEDS_INPUT"
    UNSAT = "UNSAT"
    REJECTED = "REJECTED"
    STALE_APPROVAL = "STALE_APPROVAL"
    FAILED_SAFE = "FAILED_SAFE"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"


class EligibilitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    country: str = Field(default="IN", min_length=2, max_length=8)
    account_type: str = Field(default="SMB", min_length=2, max_length=32)
    prospect_rollout_pct: int = Field(default=10, ge=0, le=100)


class ExecutionIntentSpec(BaseModel):
    """Legacy execution-side intent draft preserved for reference without colliding with strict IntentSpec."""

    model_config = ConfigDict(extra="forbid")
    product_name: str = Field(min_length=2, max_length=120)
    price_minor: int = Field(gt=0, le=100_000_000)
    currency: str = Field(default="INR", pattern="^INR$")
    interval: str = Field(default="month", pattern="^month$")
    required_modules: list[str] = Field(default_factory=list)
    excluded_modules: list[str] = Field(default_factory=list)
    limits: dict[str, int] = Field(default_factory=dict)
    eligibility: EligibilitySpec = Field(default_factory=EligibilitySpec)
    min_margin_bps: int = Field(default=3000, ge=0, le=10000)


class ProductManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = 1
    product_id: str
    product_name: str
    price_minor: int = Field(gt=0)
    currency: str = "INR"
    interval: str = "month"
    resolved_modules: list[str]
    excluded_modules: list[str] = Field(default_factory=list)
    limits: dict[str, int] = Field(default_factory=dict)
    eligibility: EligibilitySpec
    cost_minor: int = Field(ge=0)
    margin_bps: int = Field(ge=0, le=10000)
    min_margin_bps: int = Field(ge=0, le=10000)
    policy_version: str = "policy-v1"
    cost_model_version: str = "demo-v1"
    source_flag_ids: dict[str, int] = Field(default_factory=dict)
    environment_id: str = ""

    def canonical_hash(self) -> str:
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DiffOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_type: str
    action: str  # create | update | enable | disable
    target: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class LaunchPlanRecord(BaseModel):
    """Immutable planned state saved before approval (execution status kept separate)."""

    model_config = ConfigDict(extra="forbid")
    launch_id: str
    manifest: ProductManifest
    operations: list[DiffOperation]
    before_snapshot_hash: str
    policy_hash: str
    registry_hash: str
    expires_at: str

    def plan_hash(self) -> str:
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


__all__ = [
    "Bps",
    "Capability",
    "DiffOperation",
    "Discovery",
    "Eligibility",
    "EligibilitySpec",
    "ExecutionIntentSpec",
    "Id",
    "IntentSpec",
    "Issue",
    "LaunchPlanRecord",
    "LaunchState",
    "LegacyCapabilityRecord",
    "Limits",
    "Manifest",
    "Money",
    "OperationalPolicy",
    "Policy",
    "ProductManifest",
    "Registry",
    "Result",
    "Strict",
]
