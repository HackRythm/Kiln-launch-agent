from __future__ import annotations

import json
import time
from typing import Any

from kiln.config import get_settings
from kiln.execution.journal import atomic_write_json
from kiln.flagsmith.evaluator import FlagsmithEvaluator


def run_verification_matrix(flag_key: str, evaluator: FlagsmithEvaluator | None = None) -> dict[str, Any]:
    """Evaluate all 400 fixed synthetic tenants via Flagsmith SDK.

    Expects:
    - 200 eligible IN/SMB prospects -> 8..32 exposures for 10% split
    - 100 wrong country -> 0 exposures
    - 100 wrong account type -> 0 exposures
    """
    s = get_settings()
    tenants_path = s.data_dir / "tenants.json"
    tenants: list[dict[str, Any]] = json.loads(tenants_path.read_text(encoding="utf-8"))
    ev = evaluator or FlagsmithEvaluator()

    t0 = time.perf_counter()
    eligible_exposed = 0
    wrong_country_exposed = 0
    wrong_type_exposed = 0
    errors: list[str] = []

    for t in tenants:
        try:
            enabled = ev.is_feature_enabled(
                flag_key,
                tenant_id=t["id"],
                traits={"country": t["country"], "account_type": t["account_type"], "prospect": "true"},
            )
            if enabled:
                if t["cohort"] == "eligible_in_smb":
                    eligible_exposed += 1
                elif t["cohort"] == "wrong_country":
                    wrong_country_exposed += 1
                elif t["cohort"] == "wrong_account_type":
                    wrong_type_exposed += 1
        except Exception as exc:
            errors.append(f"{t['id']}: {exc}")

    elapsed_s = round(time.perf_counter() - t0, 3)
    passed = (
        len(errors) == 0
        and len(tenants) == 400
        and wrong_country_exposed == 0
        and wrong_type_exposed == 0
        and (8 <= eligible_exposed <= 32)
    )
    result = {
        "flag_key": flag_key,
        "total_tenants": len(tenants),
        "eligible_exposed": eligible_exposed,
        "wrong_country_exposed": wrong_country_exposed,
        "wrong_account_type_exposed": wrong_type_exposed,
        "errors": errors,
        "elapsed_s": elapsed_s,
        "passed": passed,
    }
    atomic_write_json(s.evidence_dir / f"matrix_{flag_key}.json", result)
    return result
