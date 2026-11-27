from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from kiln.domain.schemas import (
    Capability,
    DiffOperation,
    Discovery,
    EligibilitySpec,
    LaunchPlanRecord,
    LegacyCapabilityRecord,
    Manifest,
    OperationalPolicy,
    Policy,
    ProductManifest,
    Registry,
    Result,
)

# Fixed synthetic usage tiers enforced by the DEV A compiler cost model.
SUPPORTED_CAPABILITY_LIMITS: dict[str, dict[str, int]] = {
    "storage": {"storage_gb": 10},
    "collaboration": {"team_seats": 5},
}

DEFAULT_SIMULATED_FLAGS: dict[str, bool] = {
    "basic_chat": True,
    "document_analysis": False,
    "storage": True,
    "collaboration": False,
    "auth": True,
    "premium_model": False,
    "analytics": True,
}


class FlagsmithFeatureReader(Protocol):
    """Minimal read-only Flagsmith reader protocol compatible with FlagsmithAdminAdapter."""

    def list_features(self) -> list[dict[str, Any]]: ...


def _parse_positive_int_flag_id(cap_id: str, raw_flag_id: str) -> int:
    """Strictly convert a string Flagsmith feature ID to an integer without inventing defaults."""
    if not isinstance(raw_flag_id, str) or not raw_flag_id.strip():
        raise ValueError(f"Missing Flagsmith feature ID for capability '{cap_id}'")
    trimmed = raw_flag_id.strip()
    if not (trimmed.isascii() and trimmed.isdigit()):
        raise ValueError(
            f"Incompatible non-numeric Flagsmith feature ID '{raw_flag_id}' for capability '{cap_id}'"
        )
    parsed = int(trimmed)
    if parsed <= 0:
        raise ValueError(f"Flagsmith feature ID for capability '{cap_id}' must be positive, got {parsed}")
    return parsed


def manifest_to_product_manifest(
    manifest: Manifest,
    *,
    operational_policy: OperationalPolicy | None = None,
) -> ProductManifest:
    """Convert a validated DEV A intelligence Manifest into DEV B's ProductManifest."""
    validated = Manifest.model_validate(manifest.model_dump())

    if not validated.product_id.strip():
        raise ValueError("Manifest product_id cannot be empty")
    if not validated.environment_id.strip():
        raise ValueError("Manifest environment_id cannot be empty")
    if not validated.policy_version.strip():
        raise ValueError("Manifest policy_version cannot be empty")
    if not validated.cost_model_version.strip():
        raise ValueError("Manifest cost_model_version cannot be empty")
    if not validated.resolved_modules:
        raise ValueError("Manifest resolved_modules cannot be empty")
    if len(set(validated.resolved_modules)) != len(validated.resolved_modules):
        raise ValueError("Manifest resolved_modules contains duplicates")

    resolved_set = set(validated.resolved_modules)
    required_set = set(validated.spec.required_modules)
    excluded_set = set(validated.spec.excluded_modules)

    if not required_set.issubset(resolved_set):
        missing = sorted(required_set - resolved_set)
        raise ValueError(f"Manifest resolved_modules missing required modules: {missing}")
    if resolved_set & excluded_set:
        overlap = sorted(resolved_set & excluded_set)
        raise ValueError(f"Manifest resolved_modules contains excluded modules: {overlap}")

    expected_contribution = validated.spec.price_minor - validated.cost_minor
    if validated.contribution_minor != expected_contribution:
        raise ValueError(
            f"Manifest contribution_minor mismatch: {validated.contribution_minor} != {expected_contribution}"
        )
    expected_margin_bps = (expected_contribution * 10000) // validated.spec.price_minor
    if validated.margin_bps != expected_margin_bps:
        raise ValueError(f"Manifest margin_bps mismatch: {validated.margin_bps} != {expected_margin_bps}")
    if not (0 <= validated.margin_bps <= 10000):
        raise ValueError(f"Manifest margin_bps {validated.margin_bps} out of range [0, 10000]")
    if validated.margin_bps < validated.spec.min_margin_bps:
        raise ValueError(
            f"Manifest margin_bps {validated.margin_bps} below spec minimum {validated.spec.min_margin_bps}"
        )

    if operational_policy is not None:
        op = OperationalPolicy.model_validate(operational_policy.model_dump())
        if validated.spec.currency != op.allowed_currency:
            raise ValueError(
                f"Currency '{validated.spec.currency}' violates policy allowed_currency '{op.allowed_currency}'"
            )
        if validated.spec.eligibility.prospect_rollout_pct > op.max_rollout_pct:
            raise ValueError(
                f"Rollout {validated.spec.eligibility.prospect_rollout_pct}% exceeds policy max {op.max_rollout_pct}%"
            )
        if validated.margin_bps < op.minimum_margin_bps:
            raise ValueError(
                f"Margin {validated.margin_bps} bps below policy minimum {op.minimum_margin_bps} bps"
            )
        if validated.policy_version != op.policy_version:
            raise ValueError(
                f"Manifest policy_version '{validated.policy_version}' != '{op.policy_version}'"
            )

    missing_flags = sorted(resolved_set - set(validated.source_flag_ids))
    if missing_flags:
        raise ValueError(f"Manifest source_flag_ids missing resolved modules: {missing_flags}")

    int_flag_ids: dict[str, int] = {
        cap_id: _parse_positive_int_flag_id(cap_id, raw_id)
        for cap_id, raw_id in sorted(validated.source_flag_ids.items())
    }

    return ProductManifest(
        schema_version=validated.schema_version,
        product_id=validated.product_id,
        product_name=validated.spec.product_name,
        price_minor=validated.spec.price_minor,
        currency=validated.spec.currency,
        interval=validated.spec.interval,
        resolved_modules=list(validated.resolved_modules),
        excluded_modules=list(validated.spec.excluded_modules),
        limits={
            "storage_gb": validated.spec.limits.storage_gb,
            "team_seats": validated.spec.limits.team_seats,
        },
        eligibility=EligibilitySpec(
            country=validated.spec.eligibility.country,
            account_type=validated.spec.eligibility.account_type,
            prospect_rollout_pct=validated.spec.eligibility.prospect_rollout_pct,
        ),
        cost_minor=validated.cost_minor,
        margin_bps=validated.margin_bps,
        min_margin_bps=validated.spec.min_margin_bps,
        policy_version=validated.policy_version,
        cost_model_version=validated.cost_model_version,
        source_flag_ids=int_flag_ids,
        environment_id=validated.environment_id,
    )


def result_to_product_manifest(
    result: Result,
    *,
    operational_policy: OperationalPolicy | None = None,
) -> ProductManifest:
    """Convert a READY_FOR_APPROVAL DEV A Result into DEV B's ProductManifest; reject non-ready results."""
    validated = Result.model_validate(result.model_dump())
    if validated.status != "READY_FOR_APPROVAL" or validated.manifest is None:
        codes = [issue.code for issue in validated.issues]
        raise ValueError(
            f"Cannot prepare launch from Result with status={validated.status!r} and issues={codes}"
        )
    return manifest_to_product_manifest(validated.manifest, operational_policy=operational_policy)


def result_to_launch_plan(
    result: Result,
    *,
    launch_id: str,
    before_snapshot_hash: str,
    expires_at: str,
    operations: list[DiffOperation] | None = None,
    operational_policy: OperationalPolicy | None = None,
) -> LaunchPlanRecord:
    """Build an unapproved DEV B LaunchPlanRecord from a validated DEV A Result."""
    if not launch_id.strip():
        raise ValueError("launch_id cannot be empty")
    if not before_snapshot_hash.strip():
        raise ValueError("before_snapshot_hash cannot be empty")
    if not expires_at.strip():
        raise ValueError("expires_at cannot be empty")
    datetime.fromisoformat(expires_at)

    product_manifest = result_to_product_manifest(result, operational_policy=operational_policy)
    assert result.manifest is not None  # guaranteed by result_to_product_manifest
    if not result.manifest.policy_hash.strip() or not result.manifest.registry_hash.strip():
        raise ValueError("Manifest policy_hash and registry_hash are required for LaunchPlanRecord")

    return LaunchPlanRecord(
        launch_id=launch_id,
        manifest=product_manifest,
        operations=list(operations or []),
        before_snapshot_hash=before_snapshot_hash,
        policy_hash=result.manifest.policy_hash,
        registry_hash=result.manifest.registry_hash,
        expires_at=expires_at,
    )


def discovery_from_flagsmith_reader(
    reader: FlagsmithFeatureReader,
    environment_id: str,
    registry: Registry,
) -> Discovery:
    """Build a read-only DEV A Discovery snapshot using DEV B's Flagsmith reader."""
    if not environment_id.strip():
        raise ValueError("environment_id cannot be empty")
    features = reader.list_features()
    by_name: dict[str, str] = {}
    for feat in features:
        name = feat.get("name")
        fid = feat.get("id")
        if isinstance(name, str) and fid is not None and not isinstance(fid, bool):
            by_name[name] = str(fid)

    flag_ids: dict[str, str] = {}
    for cap in registry.capabilities.values():
        if cap.flag in by_name:
            flag_ids[cap.flag] = by_name[cap.flag]
    return Discovery(environment_id=environment_id, flag_ids=flag_ids)


def legacy_registry_to_canonical(
    records: list[dict[str, Any]],
    *,
    version: str = "synthetic-v1",
) -> Registry:
    """Deterministically convert DEV B's list-style registry into DEV A's strict Registry."""
    if not isinstance(records, list) or not records:
        raise ValueError("Legacy registry must be a non-empty list")
    capabilities: dict[str, Capability] = {}
    for item in records:
        rec = LegacyCapabilityRecord.model_validate(item)
        if rec.id in capabilities:
            raise ValueError(f"Duplicate capability ID in legacy registry: '{rec.id}'")
        capabilities[rec.id] = Capability(
            flag=rec.flag_key,
            dependencies=list(rec.dependencies),
            conflicts=list(rec.conflicts),
            cost_minor=rec.monthly_cost_inr * 100,
        )
    return Registry(version=version, capabilities=capabilities)


def canonical_registry_to_legacy(
    registry: Registry,
    *,
    simulated_flags: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """Convert DEV A's strict Registry into DEV B's seed-compatible list format losslessly."""
    validated = Registry.model_validate(registry.model_dump())
    sim_map = DEFAULT_SIMULATED_FLAGS if simulated_flags is None else simulated_flags
    records: list[dict[str, Any]] = []
    for cap_id, cap in validated.capabilities.items():
        if cap.cost_minor % 100 != 0:
            raise ValueError(
                f"Capability '{cap_id}' cost_minor={cap.cost_minor} is not an exact integer INR amount"
            )
        if cap_id not in sim_map:
            raise ValueError(f"Missing simulated flag classification for capability '{cap_id}'")
        records.append(
            {
                "id": cap_id,
                "flag_key": cap.flag,
                "dependencies": list(cap.dependencies),
                "conflicts": list(cap.conflicts),
                "monthly_cost_inr": cap.cost_minor // 100,
                "simulated": sim_map[cap_id],
            }
        )
    return records


def operational_policy_to_policy(op: OperationalPolicy) -> Policy:
    """Map unified OperationalPolicy into DEV A's strict compiler Policy."""
    validated = OperationalPolicy.model_validate(op.model_dump())
    return Policy(
        version=validated.policy_version,
        other_cost_minor=validated.flat_other_cost_minor,
        minimum_margin_bps=validated.minimum_margin_bps,
    )


def legacy_policy_to_operational_policy(
    raw: dict[str, Any],
    *,
    minimum_margin_bps: int = 0,
) -> OperationalPolicy:
    """Map DEV B's legacy POLICY dict into OperationalPolicy without dropping constraints."""
    if not isinstance(raw, dict):
        raise ValueError("Policy payload must be a JSON object")
    required = {
        "policy_version",
        "cost_model_version",
        "flat_other_cost_minor",
        "allowed_currency",
        "max_rollout_pct",
    }
    missing = sorted(required - set(raw))
    if missing:
        raise ValueError(f"Legacy policy missing required fields: {missing}")
    return OperationalPolicy.model_validate(
        {
            "policy_version": raw["policy_version"],
            "cost_model_version": raw["cost_model_version"],
            "flat_other_cost_minor": raw["flat_other_cost_minor"],
            "allowed_currency": raw["allowed_currency"],
            "minimum_margin_bps": raw.get("minimum_margin_bps", minimum_margin_bps),
            "max_rollout_pct": raw["max_rollout_pct"],
        }
    )
