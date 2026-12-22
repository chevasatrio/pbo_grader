"""Manajemen state sesi dan folder sementara untuk PBO Grader (FR-02, FR-38)."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any


DEFAULT_STATE: dict[str, Any] = {
    "authenticated": False,
    "temp_dir": None,
    "kelas": None,
    "excel_bytes": None,
    "excel_filename": None,
    "excel_hash": None,
    "excel_meta": None,
    "excel_warnings": [],
    "initial_scores": {},
    "roster": [],
    "praktikum_list": [],
    "praktikum_aktif": None,
    "rubric": None,
    "submissions": {},
    "scores": {},
    "similarity_results": {},
}


def init_session_state(state: MutableMapping[str, Any]) -> None:
    """Inisialisasi kunci bawaan di session state bila belum ada."""
    for key, default in DEFAULT_STATE.items():
        if key not in state:
            if isinstance(default, list):
                state[key] = list(default)
            elif isinstance(default, dict):
                state[key] = dict(default)
            else:
                state[key] = default


def ensure_temp_dir(state: MutableMapping[str, Any], prefix: str = "pbo_grader_") -> Path:
    """Pastikan sesi memiliki folder sementara yang aktif dan kembalikan path-nya."""
    current = state.get("temp_dir")
    if isinstance(current, str) and current:
        path = Path(current)
        if path.is_dir():
            return path

    created = Path(tempfile.mkdtemp(prefix=prefix))
    state["temp_dir"] = str(created)
    return created


def cleanup_temp_dir(temp_dir: str | Path | None) -> bool:
    """Hapus folder sementara beserta isinya bila ada. Mengembalikan True jika terhapus."""
    if not temp_dir:
        return False
    path = Path(temp_dir)
    if not path.exists():
        return False
    shutil.rmtree(path, ignore_errors=True)
    return not path.exists()


def logout_session(state: MutableMapping[str, Any]) -> bool:
    """Hapus folder sementara dan kosongkan seluruh state sesi (FR-02, AC-07)."""
    temp_dir = state.get("temp_dir")
    removed = cleanup_temp_dir(temp_dir)
    state.clear()
    init_session_state(state)
    return removed


def count_graded(state: MutableMapping[str, Any]) -> int:
    """Hitung jumlah pasangan (nim, praktikum) yang sudah memiliki skor."""
    scores = state.get("scores")
    if not isinstance(scores, dict):
        return 0
    total = 0
    for per_nim in scores.values():
        if isinstance(per_nim, dict):
            total += len(per_nim)
        else:
            total += 1
    return total
