"""Uji unit untuk autentikasi dan manajemen state sesi (T0)."""

from __future__ import annotations

from pathlib import Path

from core.auth import read_configured_password, verify_password
from core.state import (
    count_graded,
    ensure_temp_dir,
    init_session_state,
    logout_session,
)


def test_read_configured_password_valid() -> None:
    assert read_configured_password({"APP_PASSWORD": "  rahasia123  "}) == "rahasia123"


def test_read_configured_password_missing_or_empty() -> None:
    assert read_configured_password(None) is None
    assert read_configured_password({}) is None
    assert read_configured_password({"APP_PASSWORD": ""}) is None
    assert read_configured_password({"APP_PASSWORD": "   "}) is None
    assert read_configured_password({"APP_PASSWORD": 12345}) is None


def test_verify_password() -> None:
    assert verify_password("rahasia123", "rahasia123") is True
    assert verify_password("salah", "rahasia123") is False
    assert verify_password("", "rahasia123") is False
    assert verify_password("rahasia123", None) is False


def test_init_and_logout_removes_temp_dir_and_clears_state() -> None:
    state: dict = {}
    init_session_state(state)
    assert state["authenticated"] is False
    assert state["roster"] == []
    assert state["temp_dir"] is None

    state["authenticated"] = True
    state["kelas"] = "SS1DS-04-REG-01"
    state["roster"] = [{"no": 1, "nim": "000000000001", "nama": "Contoh"}]
    state["scores"] = {"000000000001": {"2": 80.0}}
    temp_path = ensure_temp_dir(state)
    marker = temp_path / "dummy.txt"
    marker.write_text("uji", encoding="utf-8")

    assert temp_path.is_dir()
    assert marker.exists()
    assert count_graded(state) == 1

    removed = logout_session(state)
    assert removed is True
    assert not temp_path.exists()
    assert state["authenticated"] is False
    assert state["kelas"] is None
    assert state["roster"] == []
    assert state["scores"] == {}
    assert state["temp_dir"] is None
    assert count_graded(state) == 0


def test_ensure_temp_dir_reuses_existing_directory() -> None:
    state: dict = {}
    init_session_state(state)
    first = ensure_temp_dir(state)
    second = ensure_temp_dir(state)
    try:
        assert first == second
        assert Path(first).is_dir()
    finally:
        logout_session(state)
