import json
from pathlib import Path
from .schemas import OperationalPolicy, Policy, Registry
from .adapter import legacy_registry_to_canonical, operational_policy_to_policy


def load_registry(path: str | Path) -> Registry:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return legacy_registry_to_canonical(raw)
    return Registry.model_validate(raw)


def load_operational_policy(path: str | Path) -> OperationalPolicy:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return OperationalPolicy.model_validate(raw)


def load_policy(path: str | Path) -> Policy:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "policy_version" in raw:
        return operational_policy_to_policy(OperationalPolicy.model_validate(raw))
    return Policy.model_validate(raw)
