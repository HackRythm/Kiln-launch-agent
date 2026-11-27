from __future__ import annotations

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Money = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Bps = Annotated[int, Field(strict=True, ge=0, le=10000)]


class Strict(BaseModel):
    """Base model enforcing strict types, immutability, and closed schemas."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Limits(Strict):
    storage_gb: int = Field(ge=0, le=10)
    team_seats: int = Field(ge=0, le=5)


class Eligibility(Strict):
    country: str = Field(pattern=r"^[A-Z]{2}$")
    account_type: Literal["SMB", "ENTERPRISE"]
    prospect_rollout_pct: int = Field(ge=0, le=100)


class IntentSpec(Strict):
    product_name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]*$")
    price_minor: Money = Field(gt=0)
    currency: Literal["INR"]
    interval: Literal["month"]
    required_modules: list[Id] = Field(min_length=1, max_length=16)
    excluded_modules: list[Id] = Field(max_length=16)
    limits: Limits
    eligibility: Eligibility
    min_margin_bps: Bps


class Capability(Strict):
    flag: Id
    dependencies: list[Id]
    conflicts: list[Id]
    cost_minor: Money


class Registry(Strict):
    version: str = Field(min_length=1)
    capabilities: dict[Id, Capability]


class LegacyCapabilityRecord(Strict):
    """Strict representation of DEV B's list-style registry entry for deterministic conversion."""

    id: Id
    flag_key: Id
    dependencies: list[Id]
    conflicts: list[Id]
    monthly_cost_inr: Money
    simulated: bool


class Policy(Strict):
    version: str = Field(min_length=1)
    other_cost_minor: Money
    minimum_margin_bps: Bps


class OperationalPolicy(Strict):
    """Unified policy preserving both DEV A financial bounds and DEV B operational constraints."""

    policy_version: str = Field(min_length=1)
    cost_model_version: str = Field(min_length=1)
    flat_other_cost_minor: Money
    allowed_currency: Literal["INR"]
    minimum_margin_bps: Bps
    max_rollout_pct: int = Field(strict=True, ge=0, le=100)


class Discovery(Strict):
    environment_id: str = Field(min_length=1)
    flag_ids: dict[Id, str]


class Manifest(Strict):
    schema_version: Literal[1] = 1
    product_id: str
    spec: IntentSpec
    resolved_modules: list[Id]
    cost_minor: Money
    contribution_minor: int
    margin_bps: int
    policy_version: str
    cost_model_version: str
    source_flag_ids: dict[Id, str]
    environment_id: str
    registry_hash: str
    policy_hash: str


class Issue(Strict):
    code: str
    message: str
    witness: list[str] = Field(default_factory=list)


class Result(Strict):
    status: Literal["READY_FOR_APPROVAL", "UNSAT", "NEEDS_INPUT", "REJECTED"]
    manifest: Manifest | None = None
    issues: list[Issue] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistency(self) -> Result:
        if (self.status == "READY_FOR_APPROVAL") != (self.manifest is not None):
            raise ValueError("manifest/status mismatch")
        return self
