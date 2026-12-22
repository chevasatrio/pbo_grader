"""Uji unit pencocokan submission ke roster (T3, FR-34..FR-37)."""

from __future__ import annotations

from core.matching import (
    STATUS_COCOK,
    STATUS_GANDA,
    STATUS_KONFIRMASI,
    STATUS_TIDAK_COCOK,
    extract_nim_from_name,
    get_active_submissions_by_nim,
    get_missing_students,
    match_submissions_to_roster,
    summarize_match_counts,
)


def _roster() -> list[dict]:
    return [
        {"no": 1, "nim": "900000000001", "nama": "Mahasiswa Contoh 01"},
        {"no": 2, "nim": "900000000002", "nama": "Budi Santoso"},
        {"no": 3, "nim": "900000000003", "nama": "Siti Rahmawati"},
        {"no": 4, "nim": "900000000004", "nama": "Andi Pratama"},
    ]


def test_extract_nim_from_name() -> None:
    assert extract_nim_from_name("900000000001_NamaMahasiswa.zip") == "900000000001"
    assert extract_nim_from_name("900000000001_Nama_Modul10") == "900000000001"
    assert extract_nim_from_name("1234567890123_terlalu_panjang") is None
    assert extract_nim_from_name("tanpa_nim_sama_sekali") is None


def test_matching_nim_fuzzy_unknown_and_duplicates() -> None:
    subs = [
        {"submission_id": "s1", "source_name": "900000000001_MahasiswaContoh01"},
        {"submission_id": "s2", "source_name": "Budi_Santoso_Modul10"},
        {"submission_id": "s3", "source_name": "999999999999_OrangAsing"},
        {"submission_id": "s4", "source_name": "900000000003_Siti"},
        {"submission_id": "s5", "source_name": "900000000003_Siti_Revisi"},
    ]
    matched = match_submissions_to_roster(subs, _roster(), fuzzy_threshold=70.0)
    by_id = {m["submission_id"]: m for m in matched}

    assert by_id["s1"]["status"] == STATUS_COCOK
    assert by_id["s1"]["matched_nim"] == "900000000001"

    assert by_id["s2"]["status"] == STATUS_KONFIRMASI
    assert by_id["s2"]["matched_nim"] == "900000000002"

    assert by_id["s3"]["status"] == STATUS_TIDAK_COCOK
    assert by_id["s3"]["matched_nim"] is None

    assert by_id["s4"]["status"] == STATUS_GANDA
    assert by_id["s5"]["status"] == STATUS_GANDA
    # Tepat satu dari duplikat aktif.
    assert sum(1 for k in ("s4", "s5") if by_id[k]["active"]) == 1

    missing = get_missing_students(matched, _roster())
    assert [m["nim"] for m in missing] == ["900000000004"]

    active_map = get_active_submissions_by_nim(matched)
    assert set(active_map.keys()) == {"900000000001", "900000000002", "900000000003"}

    counts = summarize_match_counts(matched, _roster())
    assert counts[STATUS_COCOK] == 1
    assert counts[STATUS_KONFIRMASI] == 1
    assert counts[STATUS_TIDAK_COCOK] == 1
    assert counts[STATUS_GANDA] == 2
    assert counts["Belum mengumpulkan"] == 1
