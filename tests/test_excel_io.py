"""Uji unit untuk parser dan validator Excel penilaian (T1, AC-01, FR-10..FR-15)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from core.excel_io import ExcelParseError, parse_excel_bytes
from tools.make_sample_data import build_sample_excel


def _wb_to_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_sample_excel_36_students_and_no_modul_8(tmp_path: Path) -> None:
    excel_path = build_sample_excel(tmp_path / "sample.xlsx", student_count=36)
    data = excel_path.read_bytes()

    parsed = parse_excel_bytes(data)

    assert parsed.sheet_name == "Nilai Praktikum"
    assert parsed.kode_kelas == "CONTOH-01"
    assert len(parsed.students) == 36
    assert parsed.warnings == []
    assert parsed.praktikum_list == [2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14]
    assert 8 not in parsed.praktikum_list
    assert parsed.students[0].nim == "900000000001"
    assert parsed.students[0].nama == "Mahasiswa Contoh 01"
    assert parsed.students[-1].nim == "900000000036"
    assert parsed.students[-1].nama == "Mahasiswa Contoh 36"


def test_header_detected_by_text_not_fixed_position() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Nilai Praktikum"

    # Geser header ke baris 4 dan mulai dari kolom C (bukan A/B/C di baris 7).
    ws.cell(row=4, column=3, value="No")
    ws.cell(row=4, column=4, value="NIM")
    ws.cell(row=4, column=5, value="Nama Mahasiswa")
    ws.cell(row=4, column=6, value="Praktikum 2")
    ws.cell(row=4, column=7, value="Praktikum 10")

    ws.cell(row=5, column=3, value=1)
    ws.cell(row=5, column=4, value="900000000011")
    ws.cell(row=5, column=5, value="  Nama Asli Tanpa Diubah  ")
    ws.cell(row=6, column=3, value=2)
    ws.cell(row=6, column=4, value="900000000012")
    ws.cell(row=6, column=5, value="Nama Kedua")
    ws.cell(row=7, column=4, value="Rata-rata kelas")

    parsed = parse_excel_bytes(_wb_to_bytes(wb))

    assert parsed.nim_col == 4
    assert parsed.nama_col == 5
    assert parsed.praktikum_list == [2, 10]
    assert len(parsed.students) == 2
    assert parsed.students[0].nama == "  Nama Asli Tanpa Diubah  "


def test_validation_warnings_do_not_drop_or_modify_rows() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Nilai Praktikum"

    ws.cell(row=1, column=1, value="No")
    ws.cell(row=1, column=2, value="NIM")
    ws.cell(row=1, column=3, value="Nama Mahasiswa")
    ws.cell(row=1, column=4, value="Praktikum 2")

    # NIM ganda + NIM bukan 12 digit + nama kosong.
    ws.cell(row=2, column=1, value=1)
    ws.cell(row=2, column=2, value="900000000001")
    ws.cell(row=2, column=3, value="Satu")

    ws.cell(row=3, column=1, value=2)
    ws.cell(row=3, column=2, value="900000000001")
    ws.cell(row=3, column=3, value="Dua")

    ws.cell(row=4, column=1, value=3)
    ws.cell(row=4, column=2, value=12345)
    ws.cell(row=4, column=3, value="Tiga")

    ws.cell(row=5, column=1, value=4)
    ws.cell(row=5, column=2, value="900000000004")
    ws.cell(row=5, column=3, value="")

    parsed = parse_excel_bytes(_wb_to_bytes(wb))

    # Semua baris tetap dipertahankan apa adanya.
    assert len(parsed.students) == 4
    codes = {w.kode for w in parsed.warnings}
    assert "nim_ganda" in codes
    assert "nim_bukan_12_digit" in codes
    assert "nama_kosong" in codes


def test_initial_scores_loaded_and_formulas_preserved(tmp_path: Path) -> None:
    excel_path = build_sample_excel(
        tmp_path / "prefilled.xlsx",
        student_count=3,
        prefill_scores={(1, 2): 85.5, (1, 10): 90.0, (3, 14): 72.25},
    )
    data = excel_path.read_bytes()
    parsed = parse_excel_bytes(data)

    assert parsed.initial_scores["900000000001"]["2"] == 85.5
    assert parsed.initial_scores["900000000001"]["10"] == 90.0
    assert parsed.initial_scores["900000000003"]["14"] == 72.25
    assert "900000000002" not in parsed.initial_scores

    # Pastikan rumus asli tetap berada di berkas Excel sumber.
    wb = load_workbook(io.BytesIO(data), data_only=False)
    ws = wb["Nilai Praktikum"]
    assert str(ws.cell(row=9, column=16).value).startswith("=COUNT(")
    assert str(ws.cell(row=9, column=17).value).startswith("=SUM(")
    wb.close()


def test_invalid_excel_errors() -> None:
    with pytest.raises(ExcelParseError, match="kosong"):
        parse_excel_bytes(b"")

    with pytest.raises(ExcelParseError, match=r"\.xlsx"):
        parse_excel_bytes(b"bukan berkas excel sama sekali")

    # Sheet tanpa NIM dan Nama Mahasiswa.
    wb1 = Workbook()
    ws1 = wb1.active
    ws1.title = "Nilai Praktikum"
    ws1.cell(row=1, column=1, value="Kolom Salah")
    with pytest.raises(ExcelParseError, match="NIM"):
        parse_excel_bytes(_wb_to_bytes(wb1))

    # Ada NIM & Nama Mahasiswa tapi tanpa Praktikum N.
    wb2 = Workbook()
    ws2 = wb2.active
    ws2.title = "Nilai Praktikum"
    ws2.cell(row=1, column=1, value="NIM")
    ws2.cell(row=1, column=2, value="Nama Mahasiswa")
    ws2.cell(row=2, column=1, value="900000000001")
    ws2.cell(row=2, column=2, value="Satu")
    with pytest.raises(ExcelParseError, match="Praktikum N"):
        parse_excel_bytes(_wb_to_bytes(wb2))

    # Header lengkap tapi tidak ada baris mahasiswa.
    wb3 = Workbook()
    ws3 = wb3.active
    ws3.title = "Nilai Praktikum"
    ws3.cell(row=1, column=1, value="NIM")
    ws3.cell(row=1, column=2, value="Nama Mahasiswa")
    ws3.cell(row=1, column=3, value="Praktikum 2")
    with pytest.raises(ExcelParseError, match="tidak ada baris data mahasiswa"):
        parse_excel_bytes(_wb_to_bytes(wb3))
