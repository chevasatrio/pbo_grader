"""Uji unit deteksi kemiripan winnowing, baseline, klaster, dan TF-IDF (T6, AC-05)."""

from __future__ import annotations

from pathlib import Path

from core.ingest import extract_code_only_zip, extract_submissions_zip
from core.matching import get_active_submissions_by_nim, match_submissions_to_roster
from core.similarity import find_similarity_clusters, run_similarity_analysis
from tools.make_sample_data import (
    JAVA_BASELINE,
    JAVA_BASE_EXACT,
    build_baseline_sample_zip,
    build_sample_submissions_zip,
)


def test_ac05_similarity_cases_copy_rename_reorder_independent(tmp_path: Path) -> None:
    zip_path = build_sample_submissions_zip(tmp_path / "subs.zip")
    ingest = extract_submissions_zip(zip_path.read_bytes(), tmp_path / "ext")
    roster = [
        {"no": i, "nim": f"900000000{i:03d}", "nama": f"Mahasiswa Contoh {i:02d}"}
        for i in range(1, 13)
    ]
    matched = match_submissions_to_roster([s.to_dict() for s in ingest.submissions], roster)
    active = get_active_submissions_by_nim(matched)
    roster_by_nim = {s["nim"]: s for s in roster}

    res = run_similarity_analysis(
        active_submissions_by_nim=active,
        roster_by_nim=roster_by_nim,
        k=5,
        w=4,
        ambang_tinjau=70.0,
        ambang_mirip=85.0,
        normalisasi_identifier=True,
    )
    pair_map = {p["pair_key"]: p for p in res["pairs"]}

    # A & B: salinan persis
    assert pair_map["900000000005__900000000006"]["skor_kode"] >= 85.0
    assert pair_map["900000000005__900000000006"]["status_ambang"] == "Sangat mirip"

    # C & D: ganti nama variabel, method, komentar
    assert pair_map["900000000007__900000000008"]["skor_kode"] >= 85.0
    assert pair_map["900000000007__900000000008"]["status_ambang"] == "Sangat mirip"

    # E & F: urutan method ditukar
    assert pair_map["900000000009__900000000010"]["skor_kode"] >= 85.0

    # G & H: independen
    assert pair_map["900000000011__900000000012"]["skor_kode"] < 70.0
    assert pair_map["900000000011__900000000012"]["status_ambang"] == "Rendah"


def test_baseline_subtraction_reduces_shared_starter_score(tmp_path: Path) -> None:
    f_a = tmp_path / "A.java"
    f_b = tmp_path / "B.java"
    f_a.write_text(JAVA_BASELINE, encoding="utf-8")
    f_b.write_text(JAVA_BASELINE, encoding="utf-8")
    base_zip = build_baseline_sample_zip(tmp_path / "base.zip")
    base_res = extract_code_only_zip(base_zip.read_bytes(), tmp_path / "base_ext")
    baseline_files = [f.__dict__ for s in base_res.submissions for f in s.code_files]

    active = {
        "900000000001": {"files": [{"rel_path": "A.java", "abs_path": str(f_a), "ext": ".java", "kind": "code"}]},
        "900000000002": {"files": [{"rel_path": "B.java", "abs_path": str(f_b), "ext": ".java", "kind": "code"}]},
    }
    res = run_similarity_analysis(
        active_submissions_by_nim=active,
        roster_by_nim={"900000000001": {"nama": "A"}, "900000000002": {"nama": "B"}},
        baseline_files=baseline_files,
    )
    assert res["baseline_kgrams"] > 0
    assert res["pairs"][0]["skor_kode"] == 0.0


def test_union_find_clusters() -> None:
    pairs = [
        {"nim_a": "1", "nim_b": "2", "skor_kode": 90.0},
        {"nim_a": "2", "nim_b": "3", "skor_kode": 75.0},
        {"nim_a": "4", "nim_b": "5", "skor_kode": 30.0},
    ]
    clusters = find_similarity_clusters(pairs, threshold=70.0)
    assert clusters == [["1", "2", "3"]]


def test_archive_comparison(tmp_path: Path) -> None:
    f_curr = tmp_path / "Curr.java"
    f_curr.write_text(JAVA_BASE_EXACT, encoding="utf-8")
    f_arc = tmp_path / "Arc.java"
    f_arc.write_text(JAVA_BASE_EXACT, encoding="utf-8")

    active = {
        "900000000001": {"files": [{"rel_path": "Curr.java", "abs_path": str(f_curr), "ext": ".java", "kind": "code"}]},
        "900000000002": {"files": []},
    }
    archive = [
        {"source_name": "Arsip_Semester_Lalu", "files": [{"rel_path": "Arc.java", "abs_path": str(f_arc), "ext": ".java", "kind": "code"}]}
    ]
    res = run_similarity_analysis(
        active_submissions_by_nim=active,
        roster_by_nim={"900000000001": {"nama": "Satu"}, "900000000002": {"nama": "Dua"}},
        archive_submissions=archive,
    )
    assert len(res["archive_pairs"]) == 1
    assert res["archive_pairs"][0]["skor_kode"] >= 95.0
