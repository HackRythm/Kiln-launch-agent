"""Phase 0 Go/No-Go Smoke Test for Kiln Flagsmith Management API & Python SDK.

Usage:
  python scripts/flagsmith_smoke.py           # Read-only check
  python scripts/flagsmith_smoke.py --write   # Creates kiln_smoke_test flag & evaluates via SDK
"""

import argparse
import os
import sys
import time
import httpx
from dotenv import load_dotenv
from flagsmith import Flagsmith

load_dotenv()

API_URL = os.getenv("FLAGSMITH_API_URL", "http://localhost:8000/api/v1/").rstrip("/")
SDK_URL = os.getenv("FLAGSMITH_SDK_URL", "http://localhost:8000/api/v1/").rstrip("/")
TOKEN = os.getenv("FLAGSMITH_WRITE_TOKEN") or os.getenv("FLAGSMITH_READ_TOKEN", "")
PROJECT_ID = os.getenv("FLAGSMITH_PROJECT_ID", "")
SDK_KEY = os.getenv("FLAGSMITH_LAUNCH_SDK_KEY", "")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Create/verify kiln_smoke_test flag")
    args = parser.parse_args()

    if not all([TOKEN, PROJECT_ID, SDK_KEY]):
        print("[ERROR] Set FLAGSMITH_WRITE_TOKEN (or READ_TOKEN), FLAGSMITH_PROJECT_ID, and FLAGSMITH_LAUNCH_SDK_KEY in .env")
        sys.exit(1)

    headers = {"Authorization": f"Api-Key {TOKEN}"}
    with httpx.Client(base_url=API_URL, headers=headers, timeout=15.0) as client:
        r = client.get(f"/projects/{PROJECT_ID}/features/")
        print(f"[READ] GET /projects/{PROJECT_ID}/features/ -> {r.status_code}")
        r.raise_for_status()
        data = r.json()
        features = data.get("results", data) if isinstance(data, dict) else data
        print(f"       Found {len(features)} features.")

        if args.write:
            if not any(f.get("name") == "kiln_smoke_test" for f in features):
                cr = client.post(
                    f"/projects/{PROJECT_ID}/features/",
                    json={"name": "kiln_smoke_test", "type": "STANDARD", "default_enabled": True},
                )
                print(f"[WRITE] POST /projects/{PROJECT_ID}/features/ -> {cr.status_code}")
                cr.raise_for_status()
            else:
                print("[WRITE] Feature 'kiln_smoke_test' already exists.")

    fs = Flagsmith(environment_key=SDK_KEY, api_url=f"{SDK_URL}/")
    for attempt in range(1, 5):
        flags = fs.get_identity_flags(
            identifier="in_smb_001",
            traits={"country": "IN", "account_type": "SMB", "prospect": "true"},
        )
        print(f"[SDK] Attempt {attempt}: evaluated 'in_smb_001' -> {len(flags.all_flags())} flags")
        if not args.write:
            break
        try:
            enabled = flags.is_feature_enabled("kiln_smoke_test")
            print(f"[SDK] kiln_smoke_test enabled = {enabled}")
            break
        except Exception as exc:
            if attempt == 4:
                print(f"[WARN] {exc} (verify FLAGSMITH_LAUNCH_SDK_KEY matches your target environment)")
                sys.exit(1)
            time.sleep(1.5)
    print("\n[PASS] Kiln Flagsmith Phase 0 smoke test succeeded!")


if __name__ == "__main__":
    main()
