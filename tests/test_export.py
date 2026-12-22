"""Uji unit ekspor Excel, CSV, umpan balik, dan laporan kemiripan (T5, AC-06, FR-74, FR-80..FR-83)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from core.excel_io import parse_excel_bytes
from core.export import (
    build_recap_rows,
    export_excel_bytes,
    export_feedback_zip,
    export_recap_csv,
    export_similarity_excel,
    export_similarity_html,
)
from core.rubric import default_rubric
from tools.make_sample_data import build_sample_excel


def test_ac06_export_excel_preserves_formulas_and_identity(tmp_path: Path) -> None:
    src_path = build_sample_excel(tmp_path / "src.xlsx", student_count=5)
    raw = src_path.read_bytes()
    parsed = parse_excel_bytes(raw)

    rubric = default_rubric(kelas="CONTOH-01", praktikum_list=parsed.praktikum_list)
    scores = {
        "900000000001": {"2": {"skor_akhir": 76.50, "catatan": "Rapi"}, "3": {"skor_akhir": 68.85}},
        "900000000002": {"2": {"skor_akhir": 90.00}},
    }
    meta = {
        "sheet_name": parsed.sheet_name,
        "praktikum_cols": parsed.praktikum_cols,
    }
    roster = [s.to_dict() for s in parsed.students]

    recap = build_recap_rows(roster, parsed.praktikum_list, rubric, scores)
    out_bytes = export_excel_bytes(raw, meta, recap, parsed.praktikum_list)

    wb = load_workbook(io.BytesIO(out_bytes), data_only=False)
    try:
        assert "Nilai Praktikum" in wb.sheetnames
        assert "Rekap Akhir" in wb.sheetnames

        ws = wb["Nilai Praktikum"]
        # Nilai terisi di D9 dan E9 (Praktikum 2 dan 3 mahasiswa 1)
        assert ws.cell(row=9, column=4).value == 76.50
        assert ws.cell(row=9, column=5).value == 68.85
        # NIM & nama identik dengan sumber
        assert ws.cell(row=9, column=2).value == "900000000001"
        assert ws.cell(row=9, column=3).value == "Mahasiswa Contoh 01"
        # Rumus kolom P–S tetap utuh!
        assert str(ws.cell(row=9, column=16).value).startswith("=COUNT(")
        assert str(ws.cell(row=9, column=17).value).startswith("=SUM(")
        assert str(ws.cell(row=9, column=18).value).startswith("=IFERROR(AVERAGE(")
        assert str(ws.cell(row=9, column=19).value).startswith("=SUM(")

        ws_rekap = wb["Rekap Akhir"]
        assert ws_rekap.cell(row=2, column=2).value == "900000000001"
        assert ws_rekap.cell(row=2, column=3).value == "Mahasiswa Contoh 01"
    finally:
        wb.close()

    csv_bytes = export_recap_csv(recap, parsed.praktikum_list)
    csv_text = csv_bytes.decode("utf-8-sig")
    assert "900000000001" in csv_text
    assert "76.50" in csv_text

    fb_bytes = export_feedback_zip(recap, parsed.praktikum_list, scores, "CONTOH-01")
    with zipfile.ZipFile(io.BytesIO(fb_bytes), "r") as zf:
        txt = zf.read("900000000001_umpan_balik.txt").decode("utf-8")
        assert "Rapi" in txt
        assert "76.50" in txt


def test_similarity_export_xlsx_and_html_escapes_xss() -> None:
    pairs = [
        {
            "nim_a": "900000000001",
            "nama_a": "<script>alert(1)</script>",
            "nim_b": "900000000002",
            "nama_b": "Dua",
            "skor_kode": 92.5,
            "skor_laporan": 80.0,
            "status_ambang": "Sangat mirip",
            "label": "Perlu ditindaklanjuti",
            "catatan": "<b>uji</b>",
        }
    ]
    xlsx_bytes = export_similarity_excel(pairs, 10)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert "Kemiripan P10" in wb.sheetnames
    wb.close()

    html_text = export_similarity_html(pairs, 10, "CONTOH-01").decode("utf-8")
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
