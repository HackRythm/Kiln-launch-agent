from __future__ import annotations

from pathlib import Path
import pytest

from kiln.config import get_settings
from kiln.verify.matrix import run_verification_matrix


class _MockEvaluator:
    def __init__(self, eligible_mod: int = 10, leak_country: bool = False):
        self.eligible_mod = eligible_mod
        self.leak_country = leak_country

    def is_feature_enabled(self, flag_key: str, tenant_id: str, traits: dict) -> bool:
        if traits["country"] == "US" and self.leak_country:
            return True
        if traits["country"] != "IN" or traits["account_type"] != "SMB":
            return False
        num = int(tenant_id.split("_")[-1])
        return (num % self.eligible_mod) == 0


@pytest.fixture
def evidence_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str(Path("data").resolve()))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_400_tenant_matrix_passes_in_band(evidence_tmp):
    res = run_verification_matrix("kiln_business_starter_available", evaluator=_MockEvaluator(eligible_mod=10))
    assert res["total_tenants"] == 400
    assert res["eligible_exposed"] == 20
    assert res["wrong_country_exposed"] == 0
    assert res["wrong_account_type_exposed"] == 0
    assert res["passed"] is True


def test_400_tenant_matrix_fails_on_country_leak(evidence_tmp):
    res = run_verification_matrix("kiln_business_starter_available", evaluator=_MockEvaluator(leak_country=True))
    assert res["wrong_country_exposed"] == 100
    assert res["passed"] is False


def test_400_tenant_matrix_fails_outside_rollout_band(evidence_tmp):
    res = run_verification_matrix("kiln_business_starter_available", evaluator=_MockEvaluator(eligible_mod=100))
    assert res["eligible_exposed"] == 2
    assert res["passed"] is False
