import re
from .schemas import Discovery, IntentSpec, Issue, Manifest, OperationalPolicy, Policy, Registry, Result
from .graph import closure
from .costs import economics
from .manifest import digest


def compile_product(
    spec: IntentSpec,
    registry: Registry,
    policy: Policy,
    live: Discovery,
    operational_policy: OperationalPolicy | None = None,
) -> Result:
    # Revalidate even constructed or mutated nested data at the trust boundary.
    spec = IntentSpec.model_validate(spec.model_dump())
    registry = Registry.model_validate(registry.model_dump())
    policy = Policy.model_validate(policy.model_dump())
    live = Discovery.model_validate(live.model_dump())
    if operational_policy is not None:
        operational_policy = OperationalPolicy.model_validate(operational_policy.model_dump())
        if spec.currency != operational_policy.allowed_currency:
            return Result(
                status="UNSAT",
                issues=[
                    Issue(
                        code="POLICY_CURRENCY",
                        message=f"Currency {spec.currency} not allowed by policy {operational_policy.allowed_currency}",
                    )
                ],
            )
        if spec.eligibility.prospect_rollout_pct > operational_policy.max_rollout_pct:
            return Result(
                status="UNSAT",
                issues=[
                    Issue(
                        code="POLICY_ROLLOUT",
                        message=(
                            f"Rollout {spec.eligibility.prospect_rollout_pct}% exceeds policy max "
                            f"{operational_policy.max_rollout_pct}%"
                        ),
                    )
                ],
            )

    roots = list(spec.required_modules)
    if spec.limits.storage_gb:
        roots.append("storage")
    if spec.limits.team_seats:
        roots.append("collaboration")
    modules, issues = closure(roots, registry)
    selected = set(modules)
    excluded = set(spec.excluded_modules)
    for name in sorted(excluded - set(registry.capabilities)):
        issues.append(Issue(code="UNKNOWN_EXCLUSION", message=f"Unknown excluded module {name}"))
    for name in sorted(selected & excluded):
        issues.append(Issue(code="EXCLUDED_DEPENDENCY", message=f"{name} is required but excluded", witness=[name]))
    for name in modules:
        cap = registry.capabilities[name]
        for conflict in sorted(selected & set(cap.conflicts)):
            issues.append(Issue(code="CONFLICT", message=f"{name} conflicts with {conflict}", witness=[name, conflict]))
        if not live.flag_ids.get(cap.flag):
            issues.append(Issue(code="NOT_LIVE", message=f"Missing live flag {cap.flag}", witness=[name]))
    if "storage" in selected and spec.limits.storage_gb != 10:
        issues.append(Issue(code="UNSUPPORTED_TIER", message="Storage cost model supports exactly 10 GB"))
    if "collaboration" in selected and spec.limits.team_seats != 5:
        issues.append(Issue(code="UNSUPPORTED_TIER", message="Collaboration cost model supports exactly 5 seats"))
    if issues:
        return Result(status="UNSAT", issues=issues)
    cost = sum(registry.capabilities[n].cost_minor for n in modules) + policy.other_cost_minor
    min_margin = max(
        spec.min_margin_bps,
        policy.minimum_margin_bps,
        operational_policy.minimum_margin_bps if operational_policy else 0,
    )
    contribution, margin, valid = economics(spec.price_minor, cost, min_margin)
    if not valid:
        return Result(
            status="UNSAT",
            issues=[
                Issue(
                    code="MARGIN",
                    message=(
                        f"Cost {cost} paise; contribution {contribution} paise; "
                        f"margin {margin} bps below required {min_margin} bps"
                    ),
                )
            ],
        )
    ids = {n: live.flag_ids[registry.capabilities[n].flag] for n in modules}
    if len(set(ids.values())) != len(ids):
        return Result(
            status="UNSAT",
            issues=[Issue(code="FLAG_ALIAS", message="Multiple capabilities map to same live flag ID")],
        )
    return Result(
        status="READY_FOR_APPROVAL",
        manifest=Manifest(
            product_id=re.sub(r"[^a-z0-9]+", "-", spec.product_name.lower()).strip("-"),
            spec=spec,
            resolved_modules=modules,
            cost_minor=cost,
            contribution_minor=contribution,
            margin_bps=margin,
            policy_version=policy.version,
            cost_model_version=registry.version,
            source_flag_ids=ids,
            environment_id=live.environment_id,
            registry_hash=digest(registry),
            policy_hash=digest(policy),
        ),
    )
