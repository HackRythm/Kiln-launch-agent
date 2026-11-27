from __future__ import annotations

import json
from kiln.config import get_settings
from kiln.domain.schemas import LaunchPlanRecord, LaunchState
from kiln.execution.journal import append_audit_event, atomic_write_json
from kiln.flagsmith.admin import FlagsmithAdminAdapter
from kiln.verify.matrix import run_verification_matrix


class StagedExecutor:
    """Staged saga executor with lock-before-reread, readback, and gate-OFF containment."""

    def __init__(self, admin: FlagsmithAdminAdapter | None = None):
        self.settings = get_settings()
        self.admin = admin or FlagsmithAdminAdapter()

    def execute(self, launch_id: str) -> dict:
        plan_path = self.settings.state_dir / "launches" / f"{launch_id}.json"
        approval_path = self.settings.state_dir / "approvals" / f"{launch_id}.json"
        if not approval_path.exists():
            raise RuntimeError("Missing approval record; zero external writes allowed.")

        plan = LaunchPlanRecord.model_validate_json(plan_path.read_text(encoding="utf-8"))
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        if approval["plan_hash"] != plan.plan_hash():
            raise RuntimeError("STALE_APPROVAL: plan hash mismatch.")

        env_id = self.settings.flagsmith_launch_env_id
        lock_path = self.settings.state_dir / f"{env_id or 'default'}.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        if lock_path.exists():
            raise RuntimeError(f"Environment lock active: {lock_path}")
        lock_path.write_text(launch_id, encoding="utf-8")

        avail_flag_id: int | None = None
        try:
            # 1. Reread state & reject drift
            snap = self.admin.snapshot(env_id)
            if snap["hash"] != plan.before_snapshot_hash:
                append_audit_event(launch_id, LaunchState.STALE_APPROVAL.value, {"expected": plan.before_snapshot_hash, "actual": snap["hash"]})
                raise RuntimeError("STALE_APPROVAL: Flagsmith state changed since planning.")

            slug = plan.manifest.product_id.replace("-", "_")
            man_name = f"kiln_{slug}_manifest"
            avail_name = f"kiln_{slug}_available"
            seg_name = f"kiln_{slug}_eligible"

            # 2. Create manifest & availability flag OFF, read back
            f_man = self.admin.create_feature(man_name, default_enabled=True, initial_value=plan.manifest.canonical_hash())
            self.admin.set_flag_state(env_id, f_man["id"], enabled=True, value=plan.manifest.canonical_hash())
            self.admin.read_back(env_id, f_man["id"])
            append_audit_event(launch_id, "STEP_MANIFEST_WRITTEN", {"feature": man_name, "id": f_man["id"]})

            f_avail = self.admin.create_feature(avail_name, default_enabled=False)
            avail_flag_id = f_avail["id"]
            self.admin.set_flag_state(env_id, avail_flag_id, enabled=False)
            self.admin.read_back(env_id, avail_flag_id)
            append_audit_event(launch_id, "STEP_AVAIL_OFF", {"feature": avail_name, "id": avail_flag_id})

            # 3. Create segment & override OFF, read back
            seg = self.admin.create_segment(
                seg_name,
                country=plan.manifest.eligibility.country,
                account_type=plan.manifest.eligibility.account_type,
                rollout_pct=plan.manifest.eligibility.prospect_rollout_pct,
            )
            self.admin.set_segment_override(env_id, avail_flag_id, seg["id"], enabled=False)
            self.admin.read_back(env_id, avail_flag_id)
            append_audit_event(launch_id, "STEP_SEGMENT_OVERRIDE_OFF", {"segment": seg_name, "id": seg["id"]})

            # 4. Enable availability override last & verify 400-tenant matrix
            self.admin.set_segment_override(env_id, avail_flag_id, seg["id"], enabled=True)
            self.admin.read_back(env_id, avail_flag_id)
            matrix_result = run_verification_matrix(avail_name)
            if not matrix_result["passed"]:
                raise RuntimeError(f"Verification matrix failed: {matrix_result}")

            status = {"launch_id": launch_id, "state": LaunchState.LIVE.value, "avail_flag": avail_name, "matrix": matrix_result}
            atomic_write_json(self.settings.state_dir / "status" / f"{launch_id}.json", status)
            append_audit_event(launch_id, LaunchState.LIVE.value, status)
            return status

        except Exception as exc:
            # Preapproved gate-OFF containment
            containment_ok = False
            if avail_flag_id is not None:
                try:
                    self.admin.set_flag_state(env_id, avail_flag_id, enabled=False)
                    containment_ok = True
                except Exception:
                    containment_ok = False
            final_state = LaunchState.FAILED_SAFE.value if containment_ok else LaunchState.RECOVERY_REQUIRED.value
            append_audit_event(launch_id, final_state, {"error": str(exc), "containment_ok": containment_ok})
            atomic_write_json(self.settings.state_dir / "status" / f"{launch_id}.json", {"launch_id": launch_id, "state": final_state, "error": str(exc)})
            raise
        finally:
            if lock_path.exists():
                lock_path.unlink()
