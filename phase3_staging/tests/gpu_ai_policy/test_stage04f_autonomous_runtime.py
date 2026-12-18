from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from stage04f_management_autonomous import calendar_eta


def test_calendar_eta_waits_for_checkpoint_throughput() -> None:
    assert calendar_eta(10**9, 0) is None


def test_calendar_eta_handles_overflow_without_crashing_runner() -> None:
    assert calendar_eta(10**30, 1e-30) is None


def test_calendar_eta_uses_active_availability_factor() -> None:
    now = dt.datetime(2026, 12, 18, tzinfo=dt.timezone.utc)
    result = calendar_eta(640, 2, availability=0.5, now=now)
    assert result == "2026-12-18T00:10:40+00:00"
