"""Test-wide safety net: tests must never write into the project's real data/ folder."""

import os

os.environ.setdefault("AUTOAPPLY_FAKE_AI", "1")   # before autoapply.ai is imported: tests never call the real API
os.environ.setdefault("AUTOAPPLY_BROWSER", "chrome")   # the tests were written against Chromium

import pytest

from autoapply import rejected
from autoapply.config import PROJECT_DIR

REAL_DATA = PROJECT_DIR / "data"


@pytest.fixture(autouse=True)
def _never_touch_real_data(tmp_path, monkeypatch):
    """Point every per-run data file at a tmp path, and fail loudly if a test writes to data/."""
    monkeypatch.setattr(rejected, "REJECTED", tmp_path / "rejected.json")

    real_write = type(REAL_DATA).write_text

    def guarded(self, *a, **k):
        if REAL_DATA in self.parents:
            raise AssertionError(f"test tried to write the real {self}; use a tmp path")
        return real_write(self, *a, **k)

    monkeypatch.setattr(type(REAL_DATA), "write_text", guarded)
