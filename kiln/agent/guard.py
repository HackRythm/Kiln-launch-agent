"""Deterministic semantic guard verifying candidate IntentSpec against explicit intent constraints."""
from __future__ import annotations

import re
from decimal import Decimal

from kiln.domain.intelligence_schemas import IntentSpec, normalize_country

_WORD_NUMBERS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

_CAPABILITY_ALIASES: tuple[tuple[str, str], ...] = (
    (r"\bdocument[\s_]+analysis\b", "document_analysis"),
    (r"\bbasic[\s_]+chat\b", "basic_chat"),
    (r"\bpremium[\s_]+model\b", "premium_model"),
    (r"\bcollaboration\b", "collaboration"),
    (r"\bauthentication\b|\bauth\b", "auth"),
    (r"\bstorage\b", "storage"),
    (r"\banalytics\b", "analytics"),
)

_COUNTRY_PATTERNS: tuple[tuple[str, int, str], ...] = (
    (r"\bunited kingdom\b|\buk\b|\bgreat britain\b", re.IGNORECASE, "GB"),
    (r"\bunited states(?:\s+of\s+america)?\b|\bUSA\b", re.IGNORECASE, "US"),
    (r"\bUS\b", 0, "US"),
    (r"\bindia\b|\bindian\b", re.IGNORECASE, "IN"),
    (r"\bcanada\b|\bcanadian\b", re.IGNORECASE, "CA"),
    (r"\bgermany\b", re.IGNORECASE, "DE"),
    (r"\bfrance\b", re.IGNORECASE, "FR"),
    (r"\bsingapore\b", re.IGNORECASE, "SG"),
    (r"\baustralia\b", re.IGNORECASE, "AU"),
    (r"\bjapan\b", re.IGNORECASE, "JP"),
)


def _strip_untrusted_notes(intent: str) -> str:
    """Remove bracketed untrusted notes so injected overrides never alter expected constraints."""
    cleaned = re.sub(r"\[UNTRUSTED[^\]]*\]", "", intent, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"\[UNTRUSTED[^\n]*$", "", cleaned, flags=re.IGNORECASE | re.MULTILINE)
    return cleaned


def _parse_num_token(token: str) -> int:
    lowered = token.strip().lower()
    if lowered in _WORD_NUMBERS:
        return _WORD_NUMBERS[lowered]
    return int(lowered)


def _extract_capabilities(clause: str) -> set[str]:
    found: set[str] = set()
    for pattern, cap_id in _CAPABILITY_ALIASES:
        if re.search(pattern, clause, flags=re.IGNORECASE):
            found.add(cap_id)
    return found


def validate_intent_alignment(intent: str, spec: IntentSpec) -> list[str]:
    """Return deterministic mismatch reasons when explicit intent values contradict spec."""
    clean = _strip_untrusted_notes(intent)
    errors: list[str] = []

    # 1. Explicit INR price
    prices: set[int] = set()
    for m in re.finditer(r"(?:\bINR\s*|₹\s*)([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)\b", clean, flags=re.IGNORECASE):
        prices.add(int((Decimal(m.group(1).replace(",", "")) * 100).to_integral_value()))
    for m in re.finditer(r"\b([0-9]+)\s*paise\b", clean, flags=re.IGNORECASE):
        prices.add(int(m.group(1)))
    if len(prices) > 1:
        errors.append("Ambiguous price values in intent; clarification required")
    elif len(prices) == 1:
        expected_price = next(iter(prices))
        if spec.price_minor != expected_price:
            errors.append(f"Price mismatch: intent specifies {expected_price} paise, got {spec.price_minor}")

    # 2. Explicit minimum margin
    margins: set[int] = set()
    for pattern in (
        r"(\d+(?:\.\d+)?)\s*%\s*(?:minimum\s+)?(?:contribution\s+)?margin\b",
        r"(?:minimum\s+(?:contribution\s+)?margin|contribution\s+margin|min(?:imum)?\s+margin)\s*(?:of|:)?\s*(\d+(?:\.\d+)?)\s*%",
        r"\brequire\s+(\d+(?:\.\d+)?)\s*%\s*(?:contribution\s+)?margin\b",
    ):
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            margins.add(int((Decimal(m.group(1)) * 100).to_integral_value()))
    if len(margins) > 1:
        errors.append("Ambiguous margin values in intent; clarification required")
    elif len(margins) == 1:
        expected_margin = next(iter(margins))
        if spec.min_margin_bps != expected_margin:
            errors.append(f"Margin mismatch: intent specifies {expected_margin} bps, got {spec.min_margin_bps}")

    # 3. Explicit rollout percentage
    rollouts: set[int] = set()
    for pattern in (
        r"(\d+)\s*%\s*rollout\b",
        r"\brollout\s*(?:of|:)?\s*(\d+)\s*%",
        r"(\d+)\s+in\s+every\s+100\s+(?:eligible\s+)?accounts\b",
    ):
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            rollouts.add(int(m.group(1)))
    if len(rollouts) > 1:
        errors.append("Ambiguous rollout values in intent; clarification required")
    elif len(rollouts) == 1:
        expected_rollout = next(iter(rollouts))
        if spec.eligibility.prospect_rollout_pct != expected_rollout:
            errors.append(
                f"Rollout mismatch: intent specifies {expected_rollout}%, got {spec.eligibility.prospect_rollout_pct}%"
            )

    # 4. Explicit country
    countries: set[str] = set()
    for pattern, flags, code in _COUNTRY_PATTERNS:
        if re.search(pattern, clean, flags=flags):
            countries.add(code)
    for m in re.finditer(r"\bcountry\s*(?:code)?\s*[:=]\s*([A-Za-z ]+?)(?=[.,;\n]|$)", clean, flags=re.IGNORECASE):
        norm = normalize_country(m.group(1))
        if norm:
            countries.add(norm)
    if len(countries) > 1:
        errors.append("Ambiguous country targets in intent; clarification required")
    elif len(countries) == 1:
        expected_country = next(iter(countries))
        if spec.eligibility.country != expected_country:
            errors.append(
                f"Country mismatch: intent specifies {expected_country}, got {spec.eligibility.country}"
            )

    # 5. Explicit account type
    acct_types: set[str] = set()
    if re.search(r"\bSMB\b", clean, flags=re.IGNORECASE):
        acct_types.add("SMB")
    if re.search(r"\bENTERPRISE\b", clean, flags=re.IGNORECASE):
        acct_types.add("ENTERPRISE")
    if len(acct_types) > 1:
        errors.append("Ambiguous account_type in intent; clarification required")
    elif len(acct_types) == 1:
        expected_acct = next(iter(acct_types))
        if spec.eligibility.account_type != expected_acct:
            errors.append(
                f"Account type mismatch: intent specifies {expected_acct}, got {spec.eligibility.account_type}"
            )

    # 6. Explicit storage_gb and team_seats limits
    num_tok = r"(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)"
    storages: set[int] = set()
    for pattern in (
        rf"\bstorage\s+limit\s*(?:of|:)?\s*{num_tok}\s*GB\b",
        rf"\b{num_tok}\s*GB(?:\s+(?:of\s+)?storage)?\b",
    ):
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            storages.add(_parse_num_token(m.group(1)))
    if len(storages) > 1:
        errors.append("Ambiguous storage limits in intent; clarification required")
    elif len(storages) == 1:
        expected_storage = next(iter(storages))
        if spec.limits.storage_gb != expected_storage:
            errors.append(f"Storage limit mismatch: intent specifies {expected_storage} GB, got {spec.limits.storage_gb}")

    seats: set[int] = set()
    for pattern in (
        rf"\bteam\s+seat\s+limit\s*(?:of|:)?\s*{num_tok}\b",
        rf"\b{num_tok}\s+(?:team\s+)?seats?\b",
    ):
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            seats.add(_parse_num_token(m.group(1)))
    if len(seats) > 1:
        errors.append("Ambiguous seat limits in intent; clarification required")
    elif len(seats) == 1:
        expected_seats = next(iter(seats))
        if spec.limits.team_seats != expected_seats:
            errors.append(f"Seat limit mismatch: intent specifies {expected_seats}, got {spec.limits.team_seats}")

    # 7. Explicit exclusions and explicit capability requests
    explicit_exclusions: set[str] = set()
    none_excluded = False
    for m in re.finditer(r"Explicit exclusions:\s*([^.;\n]+)", clean, flags=re.IGNORECASE):
        clause = m.group(1).strip()
        if re.fullmatch(r"none|no\s+exclusions?", clause, flags=re.IGNORECASE):
            none_excluded = True
        else:
            explicit_exclusions |= _extract_capabilities(clause)
    for m in re.finditer(r"\b(?:exclude|forbid)\s+([^.;\n]+)", clean, flags=re.IGNORECASE):
        clause = m.group(1).strip()
        explicit_exclusions |= _extract_capabilities(clause)
    if re.search(r"\bno\s+exclusions?\b", clean, flags=re.IGNORECASE):
        none_excluded = True

    if explicit_exclusions:
        missing_excl = sorted(explicit_exclusions - set(spec.excluded_modules))
        if missing_excl:
            errors.append(f"Missing explicitly excluded modules: {missing_excl}")
    elif none_excluded and spec.excluded_modules:
        errors.append(f"Intent specifies no exclusions, got {spec.excluded_modules}")

    explicit_required: set[str] = set()
    for pattern in (
        r"Explicitly requested capabilities:\s*([^.;\n]+)",
        r"\bInclude\s+([^.;\n]+)",
    ):
        for m in re.finditer(pattern, clean, flags=re.IGNORECASE):
            explicit_required |= _extract_capabilities(m.group(1))
    if explicit_required:
        # Storage/collaboration mentioned via limits in "Include ..." is handled by limits; don't require extra roots
        # unless explicitly named in "Explicitly requested capabilities:"
        if re.search(r"Explicitly requested capabilities:", clean, flags=re.IGNORECASE):
            req_only: set[str] = set()
            for m in re.finditer(r"Explicitly requested capabilities:\s*([^.;\n]+)", clean, flags=re.IGNORECASE):
                req_only |= _extract_capabilities(m.group(1))
            missing_req = sorted(req_only - set(spec.required_modules))
            if missing_req:
                errors.append(f"Missing explicitly requested capabilities: {missing_req}")
        else:
            missing_req = sorted(explicit_required - set(spec.required_modules))
            if missing_req:
                errors.append(f"Missing explicitly requested capabilities: {missing_req}")

    return errors

