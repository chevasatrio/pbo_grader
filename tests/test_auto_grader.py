"""Uji unit dan integrasi untuk auto-grader statis (core/auto_grader.py & UI)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from docx import Document

from core.auto_grader import (
    AutoGradeConfig,
    ComponentScoreRule,
    auto_grade_batch,
    auto_grade_single,
    classify_component,
)
from core.ingest import extract_submissions_zip
from core.matching import get_active_submissions_by_nim, match_submissions_to_roster
from core.rubric import Component, LatePolicy, default_rubric
from tools.make_sample_data import JAVA_BASE_EXACT, build_sample_submissions_zip


def _make_full_docx(path: Path, with_images: int = 2) -> None:
    doc = Document()
    doc.add_heading("Pendahuluan dan Tujuan", level=1)
    doc.add_paragraph(
        "Laporan praktikum ini membahas implementasi exception handling pada program Java. "
        "Tujuan praktikum adalah memahami penggunaan blok try, catch, finally, dan Scanner."
    )
    doc.add_heading("Implementasi", level=1)
    doc.add_paragraph(
        "Program AplikasiKasir menggunakan class dan method terpisah untuk menghitung diskon "
        "dan mencetak struk dengan validasi input pengguna."
    )
    doc.add_heading("Hasil dan Tangkapan Layar", level=1)
    doc.add_paragraph("Output pengujian ditampilkan pada Gambar 1 dan Gambar 2 berikut.")
    doc.add_heading("Analisis dan Pembahasan", level=1)
    doc.add_paragraph(
        "Pada saat input tidak sesuai tipe data, exception ditangkap oleh blok catch sehingga "
        "program tidak berhenti mendadak. Karena penggunaan Scanner pada finally ditutup dengan "
        "baik, sumber daya sistem dapat dilepas. Hasil output sesuai rancangan dan analisis error "
        "menunjukkan bahwa method hitungDiskon bekerja dengan benar untuk setiap batas nilai. "
        "Pembahasan tambahan ini menjelaskan mengapa validasi input dan struktur class yang rapi "
        "mempermudah pemeliharaan kode serta pengujian aplikasi secara menyeluruh."
    )
    doc.add_heading("Kesimpulan", level=1)
    doc.add_paragraph(
        "Berdasarkan pengujian yang telah dilakukan, penerapan exception handling membuat program "
        "lebih tangguh dalam menangani kesalahan input pengguna."
    )
    doc.save(str(path))

    # Sisipkan file gambar dummy di word/media/ untuk menguji deteksi screenshot DOCX.
    if with_images > 0:
        tmp_zip = path.with_suffix(".tmp.zip")
        with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp_zip, "w") as zout:
            for item in zin.infolist():
                zout.writestr(item, zin.read(item.filename))
            for idx in range(1, with_images + 1):
                zout.writestr(f"word/media/image{idx}.png", b"\x89PNG\r\n\x1a\n")
        tmp_zip.replace(path)


def test_classify_component_categories() -> None:
    assert classify_component("Pendahuluan dan tujuan") == "pendahuluan"
    assert classify_component("Implementasi kode") == "implementasi"
    assert classify_component("Hasil dan tangkapan layar") == "hasil"
    assert classify_component("Analisis") == "analisis"
    assert classify_component("Kesimpulan") == "kesimpulan"
    assert classify_component("Kelengkapan dokumen") == "kelengkapan"
    assert classify_component("Kriteria Tambahan") == "umum"


def test_default_rubric_report_only_without_implementasi_kode(tmp_path: Path) -> None:
    rubric = default_rubric()
    comp_names = [c.nama for c in rubric.komponen_default]
    assert "Implementasi kode" not in comp_names
    assert sum(c.bobot for c in rubric.komponen_default) == 100.0

    # Mahasiswa hanya mengumpulkan laporan DOCX berisi screenshot kode & output (tanpa .java).
    docx_full = tmp_path / "laporan_saja.docx"
    _make_full_docx(docx_full, with_images=2)
    sub_report_only = {
        "files": [
            {"rel_path": "laporan_saja.docx", "abs_path": str(docx_full), "ext": ".docx", "kind": "report"},
        ],
        "latest_timestamp": None,
    }
    cfg = AutoGradeConfig(target_report_words=80, target_gambar=2)
    res = auto_grade_single("900000000001", sub_report_only, rubric, 10, cfg)
    assert not res.skipped and res.record is not None
    assert res.record["skor_akhir"] == 100.0


def test_custom_per_component_score_rules(tmp_path: Path) -> None:
    rubric = default_rubric()
    docx_full = tmp_path / "laporan.docx"
    _make_full_docx(docx_full, with_images=1)  # hanya 1 gambar -> Hasil jadi 'sebagian'
    sub = {
        "files": [{"rel_path": "laporan.docx", "abs_path": str(docx_full), "ext": ".docx", "kind": "report"}],
        "latest_timestamp": None,
    }
    cfg = AutoGradeConfig(
        target_report_words=80,
        target_gambar=2,
        rules_by_component={
            "Hasil dan tangkapan layar": ComponentScoreRule(
                skor_penuh=100.0, skor_sebagian=60.0, skor_scan=70.0, skor_kosong=0.0
            ),
        },
    )
    res = auto_grade_single("900000000001", sub, rubric, 10, cfg)
    assert res.record is not None
    assert res.record["nilai_komponen"]["Hasil dan tangkapan layar"] == 60.0
    assert res.record["rincian_otomatis"]["Hasil dan tangkapan layar"]["tier"] == "sebagian"


def test_complete_submission_scores_higher_than_code_only_and_incomplete(tmp_path: Path) -> None:
    rubric = default_rubric()
    cfg = AutoGradeConfig(
        target_loc=25,
        target_report_words=100,
        use_javac=False,
        required_keywords=["try", "catch", "Scanner"],
    )

    code_full = tmp_path / "AplikasiKasir.java"
    code_full.write_text(JAVA_BASE_EXACT, encoding="utf-8")
    docx_full = tmp_path / "laporan.docx"
    _make_full_docx(docx_full, with_images=2)

    code_short = tmp_path / "Main.java"
    code_short.write_text("class Main { public static void main(String[] a) {} }\n", encoding="utf-8")

    sub_full = {
        "files": [
            {"rel_path": "AplikasiKasir.java", "abs_path": str(code_full), "ext": ".java", "kind": "code"},
            {"rel_path": "laporan.docx", "abs_path": str(docx_full), "ext": ".docx", "kind": "report"},
        ],
        "latest_timestamp": None,
    }
    sub_code_only = {
        "files": [
            {"rel_path": "AplikasiKasir.java", "abs_path": str(code_full), "ext": ".java", "kind": "code"},
        ],
        "latest_timestamp": None,
    }
    sub_short = {
        "files": [
            {"rel_path": "Main.java", "abs_path": str(code_short), "ext": ".java", "kind": "code"},
        ],
        "latest_timestamp": None,
    }

    res_full = auto_grade_single("900000000001", sub_full, rubric, 10, cfg)
    res_code = auto_grade_single("900000000002", sub_code_only, rubric, 10, cfg)
    res_short = auto_grade_single("900000000003", sub_short, rubric, 10, cfg)

    assert not res_full.skipped and res_full.record is not None
    assert not res_code.skipped and res_code.record is not None
    assert not res_short.skipped and res_short.record is not None

    s_full = res_full.record["skor_akhir"]
    s_code = res_code.record["skor_akhir"]
    s_short = res_short.record["skor_akhir"]

    assert s_full >= 85.0
    assert s_full > s_code >= s_short
    assert res_full.record["sumber"] == "otomatis"
    assert res_full.record["metrik_submission"]["report_image_count"] == 2
    assert set(res_full.record["metrik_submission"]["found_keywords"]) == {"try", "catch", "Scanner"}
    assert "rincian_otomatis" in res_full.record


def test_auto_grader_late_penalty_and_missing_modes(tmp_path: Path) -> None:
    rubric = default_rubric()
    rubric.terlambat = LatePolicy(mode="persen_per_hari", persen=10.0, maks_persen=50.0)
    rubric.tenggat_per_praktikum["10"] = "2026-10-01 23:59"

    code_file = tmp_path / "AplikasiKasir.java"
    code_file.write_text(JAVA_BASE_EXACT, encoding="utf-8")
    sub_late = {
        "files": [{"rel_path": "AplikasiKasir.java", "abs_path": str(code_file), "ext": ".java", "kind": "code"}],
        "latest_timestamp": "2026-10-03T10:00:00",  # terlambat 2 hari -> denda 20%
    }

    cfg_skip = AutoGradeConfig(grade_missing_as_zero=False)
    res_late = auto_grade_single("900000000001", sub_late, rubric, 10, cfg_skip)
    assert res_late.record is not None
    assert res_late.record["hari_terlambat"] == 2
    assert res_late.record["denda_persen"] == 20.0
    assert res_late.record["skor_akhir"] == pytest.approx(res_late.record["skor_praktikum"] * 0.8, abs=0.02)

    res_missing_skip = auto_grade_single("900000000099", None, rubric, 10, cfg_skip)
    assert res_missing_skip.skipped is True

    cfg_zero = AutoGradeConfig(grade_missing_as_zero=True)
    res_missing_zero = auto_grade_single("900000000099", None, rubric, 10, cfg_zero)
    assert res_missing_zero.skipped is False
    assert res_missing_zero.record is not None
    assert res_missing_zero.record["skor_akhir"] == 0.0


def test_auto_grade_batch_respects_overwrite_flag_and_invalid_rubric(tmp_path: Path) -> None:
    zip_path = build_sample_submissions_zip(tmp_path / "subs.zip")
    ingest = extract_submissions_zip(zip_path.read_bytes(), tmp_path / "ext")
    roster = [
        {"no": i, "nim": f"900000000{i:03d}", "nama": f"Mahasiswa Contoh {i:02d}"}
        for i in range(1, 14)
    ]
    matched = match_submissions_to_roster([s.to_dict() for s in ingest.submissions], roster)
    active = get_active_submissions_by_nim(matched)

    rubric = default_rubric()
    scores: dict = {
        "900000000001": {"10": {"skor_praktikum": 95.0, "skor_akhir": 95.0, "sumber": "manual"}}
    }
    cfg = AutoGradeConfig(
        target_loc=25,
        target_report_words=100,
        overwrite_existing=False,
        grade_missing_as_zero=False,
        required_keywords=["try", "catch", "Scanner"],
    )
    summary = auto_grade_batch(roster, active, rubric, 10, scores, cfg)

    assert summary["skipped_existing_count"] == 1
    assert summary["skipped_missing_count"] == 1  # NIM 900000000013 tidak kumpul
    assert summary["graded_count"] == 11
    # Nilai manual mahasiswa 01 tetap terjaga.
    assert scores["900000000001"]["10"]["sumber"] == "manual"
    assert scores["900000000001"]["10"]["skor_akhir"] == 95.0

    # Bobot tidak valid -> menolak perhitungan.
    bad_rubric = default_rubric()
    bad_rubric.komponen_default = [Component("Kode", 50.0, 100.0)]
    with pytest.raises(ValueError, match="100"):
        auto_grade_batch(roster, active, bad_rubric, 10, {}, cfg)
