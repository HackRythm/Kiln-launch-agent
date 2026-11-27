"""Generate 400 fixed synthetic tenants, registry.json, policy.json, and optionally seed cap_* flags in Flagsmith."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kiln.execution.journal import atomic_write_json
from kiln.flagsmith.admin import FlagsmithAdminAdapter

REGISTRY = [
    {"id": "basic_chat", "flag_key": "cap_basic_chat", "dependencies": ["auth"], "conflicts": [], "monthly_cost_inr": 350, "simulated": True},
    {"id": "document_analysis", "flag_key": "cap_document_analysis", "dependencies": ["storage", "auth"], "conflicts": [], "monthly_cost_inr": 250, "simulated": False},
    {"id": "storage", "flag_key": "cap_storage", "dependencies": ["auth"], "conflicts": [], "monthly_cost_inr": 150, "simulated": True},
    {"id": "collaboration", "flag_key": "cap_collaboration", "dependencies": ["auth"], "conflicts": [], "monthly_cost_inr": 100, "simulated": False},
    {"id": "auth", "flag_key": "cap_auth", "dependencies": [], "conflicts": [], "monthly_cost_inr": 50, "simulated": True},
    {"id": "premium_model", "flag_key": "cap_premium_model", "dependencies": ["basic_chat"], "conflicts": [], "monthly_cost_inr": 900, "simulated": False},
    {"id": "analytics", "flag_key": "cap_analytics", "dependencies": ["auth"], "conflicts": [], "monthly_cost_inr": 150, "simulated": True},
]

POLICY = {
    "policy_version": "policy-v1",
    "cost_model_version": "demo-v1",
    "flat_other_cost_minor": 10000,
    "allowed_currency": "INR",
    "max_rollout_pct": 100,
}


def build_400_tenants() -> list[dict]:
    tenants: list[dict] = []
    for i in range(1, 201):
        tenants.append({"id": f"in_smb_{i:03d}", "country": "IN", "account_type": "SMB", "cohort": "eligible_in_smb"})
    for i in range(1, 101):
        tenants.append({"id": f"us_smb_{i:03d}", "country": "US", "account_type": "SMB", "cohort": "wrong_country"})
    for i in range(1, 101):
        tenants.append({"id": f"in_ent_{i:03d}", "country": "IN", "account_type": "ENTERPRISE", "cohort": "wrong_account_type"})
    return tenants


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--flagsmith", action="store_true", help="Create baseline cap_* flags in Flagsmith")
    args = parser.parse_args()

    data_dir = Path("data")
    atomic_write_json(data_dir / "registry.json", REGISTRY)
    atomic_write_json(data_dir / "policy.json", POLICY)
    tenants = build_400_tenants()
    atomic_write_json(data_dir / "tenants.json", tenants)
    Path("evidence/.gitkeep").parent.mkdir(parents=True, exist_ok=True)
    Path("evidence/.gitkeep").touch()
    print(f"[OK] Wrote data/registry.json, data/policy.json, and {len(tenants)} tenants to data/tenants.json.")

    if args.flagsmith:
        admin = FlagsmithAdminAdapter()
        for cap in REGISTRY:
            admin.create_feature(cap["flag_key"], default_enabled=True, description=f"Kiln capability: {cap['id']}")
        print("[OK] Seeded cap_* capability flags in Flagsmith.")


if __name__ == "__main__":
    main()
