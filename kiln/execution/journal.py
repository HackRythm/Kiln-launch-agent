from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kiln.config import get_settings


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def append_audit_event(launch_id: str, event_type: str, detail: dict[str, Any]) -> None:
    """Append a structured audit record to evidence/audit_<launch_id>.jsonl."""
    s = get_settings()
    s.evidence_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "launch_id": launch_id,
        "event": event_type,
        "detail": detail,
    }
    audit_path = s.evidence_dir / f"audit_{launch_id}.jsonl"
    with audit_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")
