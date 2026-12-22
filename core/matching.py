"""Pencocokan submission mahasiswa ke roster berdasarkan NIM dan nama (FR-34..FR-37)."""

from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

NIM_PATTERN = re.compile(r"(?<!\d)(\d{12})(?!\d)")

STATUS_COCOK = "Cocok"
STATUS_KONFIRMASI = "Perlu konfirmasi"
STATUS_TIDAK_COCOK = "Tidak cocok"
STATUS_GANDA = "Ganda"


def extract_nim_from_name(source_name: str) -> str | None:
    """Ambil 12 digit angka berurutan pertama dari nama berkas/folder."""
    match = NIM_PATTERN.search(source_name or "")
    return match.group(1) if match else None


def _clean_name_for_fuzzy(source_name: str) -> str:
    text = re.sub(r"\.[a-zA-Z0-9]+$", "", source_name or "")
    text = re.sub(r"\bmod(ul)?\s*\d+\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bpraktikum\s*\d+\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[_\-.]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def match_submissions_to_roster(
    submissions: list[dict[str, Any]],
    roster: list[dict[str, Any]],
    fuzzy_threshold: float = 70.0,
) -> list[dict[str, Any]]:
    """Cocokkan daftar submission hasil ingest ke roster mahasiswa.

    Setiap item hasil memuat:
    - submission_id, source_name, files, latest_timestamp, root_dir
    - detected_nim: NIM 12 digit yang terdeteksi dari nama sumber (bila ada)
    - matched_nim: NIM roster yang dipilih (atau None)
    - status: Cocok | Perlu konfirmasi | Tidak cocok | Ganda
    - match_method: nim | fuzzy | manual | none
    - fuzzy_score: float | None
    - reason: catatan singkat alasan status
    - active: bool (dipakai untuk menentukan submission utama bila Ganda)
    """
    roster_by_nim: dict[str, dict[str, Any]] = {
        str(s["nim"]): s for s in roster if s.get("nim")
    }
    roster_names: list[tuple[str, str]] = [
        (str(s["nim"]), str(s.get("nama", ""))) for s in roster if s.get("nim") and s.get("nama")
    ]

    results: list[dict[str, Any]] = []
    for sub in submissions:
        source_name = str(sub.get("source_name", ""))
        detected_nim = extract_nim_from_name(source_name)

        entry = dict(sub)
        entry["detected_nim"] = detected_nim
        entry["matched_nim"] = None
        entry["status"] = STATUS_TIDAK_COCOK
        entry["match_method"] = "none"
        entry["fuzzy_score"] = None
        entry["reason"] = ""
        entry["active"] = True

        if detected_nim:
            if detected_nim in roster_by_nim:
                entry["matched_nim"] = detected_nim
                entry["status"] = STATUS_COCOK
                entry["match_method"] = "nim"
                entry["reason"] = "NIM 12 digit cocok dengan roster."
                results.append(entry)
                continue
            else:
                entry["status"] = STATUS_TIDAK_COCOK
                entry["reason"] = f"NIM {detected_nim} tidak ditemukan di roster."
                results.append(entry)
                continue

        # Fallback: pencocokan nama menggunakan rapidfuzz (FR-34).
        cleaned = _clean_name_for_fuzzy(source_name)
        best_nim: str | None = None
        best_nama: str = ""
        best_score = 0.0
        if cleaned and roster_names:
            for r_nim, r_nama in roster_names:
                score = max(
                    fuzz.token_set_ratio(cleaned.lower(), r_nama.lower()),
                    fuzz.WRatio(cleaned.lower(), r_nama.lower()),
                )
                if score > best_score:
                    best_score = float(score)
                    best_nim = r_nim
                    best_nama = r_nama

        if best_nim and best_score >= fuzzy_threshold:
            entry["matched_nim"] = best_nim
            entry["status"] = STATUS_KONFIRMASI
            entry["match_method"] = "fuzzy"
            entry["fuzzy_score"] = round(best_score, 1)
            entry["reason"] = (
                f"Tidak ada NIM; mirip dengan {best_nama} ({best_score:.1f}%)."
            )
        else:
            entry["status"] = STATUS_TIDAK_COCOK
            entry["fuzzy_score"] = round(best_score, 1) if best_score > 0 else None
            entry["reason"] = "NIM tidak ditemukan dan nama tidak cukup mirip dengan roster."

        results.append(entry)

    return recompute_duplicate_statuses(results)


def recompute_duplicate_statuses(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deteksi dan tandai NIM ganda (FR-37), mempertahankan pilihan aktif asprak."""
    by_nim: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        nim = entry.get("matched_nim")
        if nim:
            by_nim.setdefault(str(nim), []).append(entry)

    for _nim, group in by_nim.items():
        if len(group) == 1:
            single = group[0]
            single["active"] = True
            if single.get("status") == STATUS_GANDA:
                if single.get("match_method") == "manual":
                    single["status"] = STATUS_COCOK
                elif single.get("match_method") == "nim":
                    single["status"] = STATUS_COCOK
                elif single.get("match_method") == "fuzzy":
                    single["status"] = STATUS_KONFIRMASI
        else:
            # Pastikan tepat satu submission dalam grup ganda berstatus active=True.
            active_found = False
            for item in group:
                item["status"] = STATUS_GANDA
                if item.get("active") and not active_found:
                    active_found = True
                else:
                    item["active"] = False
            if not active_found:
                group[0]["active"] = True

    return entries


def get_missing_students(
    entries: list[dict[str, Any]],
    roster: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Kembalikan daftar mahasiswa di roster yang belum memiliki submission cocok."""
    submitted_nims = {
        str(e["matched_nim"])
        for e in entries
        if e.get("matched_nim") and e.get("active", True)
    }
    return [s for s in roster if str(s.get("nim", "")) not in submitted_nims]


def get_active_submissions_by_nim(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Peta NIM -> submission aktif terpilih untuk halaman Penilaian & Kemiripan."""
    mapping: dict[str, dict[str, Any]] = {}
    for entry in entries:
        nim = entry.get("matched_nim")
        if nim and entry.get("active", True):
            mapping[str(nim)] = entry
    return mapping


def summarize_match_counts(
    entries: list[dict[str, Any]],
    roster: list[dict[str, Any]],
) -> dict[str, int]:
    """Ringkasan metrik status pencocokan untuk halaman Submission."""
    counts = {
        STATUS_COCOK: 0,
        STATUS_KONFIRMASI: 0,
        STATUS_TIDAK_COCOK: 0,
        STATUS_GANDA: 0,
        "Belum mengumpulkan": len(get_missing_students(entries, roster)),
    }
    for entry in entries:
        status = entry.get("status", STATUS_TIDAK_COCOK)
        if status in counts:
            counts[status] += 1
        else:
            counts[STATUS_TIDAK_COCOK] += 1
    return counts
