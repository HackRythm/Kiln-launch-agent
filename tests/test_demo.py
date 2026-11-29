"""Tests for offline judge quickstart demo."""
from __future__ import annotations

import socket
from pathlib import Path

import pytest

from kiln.config import get_settings
from kiln.demo import run_demo


def test_offline_demo_full_execution_with_blocked_sockets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run all 6 scenarios in demo with network completely blocked."""
    # Isolate directories
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("DATA_DIR", str(Path("data").resolve()))
    get_settings.cache_clear()

    # Block socket connection
    def _blocked_connect(*args, **kwargs):
        raise RuntimeError("Blocked socket connection attempted during offline demo!")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)

    # Run demo with --no-color
    exit_code = run_demo(no_color=True)
    assert exit_code == 0

    # Verify generated receipt exists and is non-empty
    receipt_file = Path("receipts/lnch_demo_hero.md")
    assert receipt_file.exists()
    content = receipt_file.read_text(encoding="utf-8")
    assert "Kiln Launch Receipt" in content
    assert "lnch_demo_hero" in content
    assert "LIVE" in content
    assert "Eligible IN SMB Prospects" in content
    assert "DISCLOSURE" in content
