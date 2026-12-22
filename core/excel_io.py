"""Pembaca dan validator Excel penilaian praktikum PBO (FR-10 s.d. FR-15)."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

DEFAULT_SHEET_NAME = "Nilai Praktikum"
_MAX_HEADER_SCAN_ROWS = 25
_PRAKTIKUM_PATTERN = re.compile(r"\bpraktikum\s*(\d+)\b", re.IGNORECASE)
_NIM_PATTERN = re.compile(r"^\d{12}$")
_SUMMARY_ROW_MARKERS = ("rata-rata", "rata rata", "average", "rata2")


class ExcelParseError(ValueError):
    """Error yang ramah pengguna saat berkas Excel tidak sesuai format."""


@dataclass(frozen=True)
class StudentRow:
    no: Any
    nim: str
    nama: str
    row_index: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "no": self.no,
            "nim": self.nim,
            "nama": self.nama,
            "row": self.row_index,
        }


@dataclass(frozen=True)
class ValidationIssue:
    kode: str
    pesan: str
    row_index: int | None = None
    nim: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kode": self.kode,
            "pesan": self.pesan,
            "row": self.row_index,
            "nim": self.nim,
        }


@dataclass
class ParsedExcel:
    sheet_name: str
    class_info: dict[str, str]
    header_row: int
    data_start_row: int
    data_end_row: int
    no_col: int | None
    nim_col: int
    nama_col: int
    praktikum_cols: dict[int, int]
    praktikum_titles: dict[int, str]
    students: list[StudentRow] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)
    initial_scores: dict[str, dict[str, float]] = field(default_factory=dict)

    @property
    def praktikum_list(self) -> list[int]:
        return sorted(self.praktikum_cols.keys())

    @property
    def kode_kelas(self) -> str | None:
        for key, value in self.class_info.items():
            if "kode kelas" in key.lower() and value:
                return value
        return None


def _norm_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _format_nim(value: Any) -> str:
    """Konversi NIM menjadi teks tanpa mengubah isi penting."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    return str(value).strip()


def _format_nama(value: Any) -> str:
    """Baca nama mahasiswa apa adanya tanpa memotong atau mengubah huruf."""
    if value is None:
        return ""
    return str(value)


def _find_merged_anchor_value(ws: Worksheet, row: int, col: int) -> Any:
    """Kembalikan nilai sel atau sel kiri-atas bila berada di dalam merged range."""
    val = ws.cell(row=row, column=col).value
    if val is not None:
        return val
    for rng in ws.merged_cells.ranges:
        if rng.min_row <= row <= rng.max_row and rng.min_col <= col <= rng.max_col:
            return ws.cell(row=rng.min_row, column=rng.min_col).value
    return None


def _find_header_in_sheet(
    ws: Worksheet,
) -> tuple[int, int | None, int, int, dict[int, int], dict[int, str]] | None:
    """Cari baris header dan indeks kolom (1-based) berdasarkan teks judul."""
    max_row = min(ws.max_row or 0, _MAX_HEADER_SCAN_ROWS)
    max_col = ws.max_column or 0
    if max_row == 0 or max_col == 0:
        return None

    for r in range(1, max_row + 1):
        nim_col: int | None = None
        nama_col: int | None = None
        no_col: int | None = None

        for c in range(1, max_col + 1):
            label = _norm_text(_find_merged_anchor_value(ws, r, c)).lower()
            if not label:
                continue
            if nim_col is None and label == "nim":
                nim_col = c
            elif nama_col is None and label in ("nama mahasiswa", "nama"):
                nama_col = c
            elif no_col is None and label == "no":
                no_col = c

        if nim_col is not None and nama_col is not None:
            # Cari kolom Praktikum N pada baris yang sama dan satu baris di atas/bawah
            # (mis. Praktikum 2 di baris 7, judul modul di baris 8, NIM di merged 7:8).
            candidate_rows = [row for row in (r - 1, r, r + 1) if 1 <= row <= max_row]
            praktikum_cols: dict[int, int] = {}
            praktikum_titles: dict[int, str] = {}
            header_bottom = r

            for c in range(1, max_col + 1):
                for cr in candidate_rows:
                    text = _norm_text(_find_merged_anchor_value(ws, cr, c))
                    match = _PRAKTIKUM_PATTERN.search(text)
                    if match:
                        num = int(match.group(1))
                        if num not in praktikum_cols:
                            praktikum_cols[num] = c
                            subtitle = _norm_text(ws.cell(row=cr + 1, column=c).value) if cr + 1 <= (ws.max_row or 0) else ""
                            if subtitle and not _PRAKTIKUM_PATTERN.search(subtitle):
                                praktikum_titles[num] = subtitle
                            else:
                                praktikum_titles[num] = text
                            header_bottom = max(header_bottom, cr)
                        break

            # Periksa apakah NIM / Nama di-merge hingga baris bawahnya.
            for rng in ws.merged_cells.ranges:
                if rng.min_row <= r <= rng.max_row and rng.min_col <= nim_col <= rng.max_col:
                    header_bottom = max(header_bottom, rng.max_row)
                if rng.min_row <= r <= rng.max_row and rng.min_col <= nama_col <= rng.max_col:
                    header_bottom = max(header_bottom, rng.max_row)

            # Jika baris tepat di bawah baris Praktikum berisi teks subjudul (bukan angka/NIM),
            # lewati sebagai baris judul modul.
            if header_bottom == r and praktikum_cols:
                next_row = r + 1
                if next_row <= (ws.max_row or 0):
                    nim_below = _format_nim(ws.cell(row=next_row, column=nim_col).value)
                    has_subtitle = any(
                        _norm_text(ws.cell(row=next_row, column=col).value) != ""
                        for col in praktikum_cols.values()
                    )
                    if not nim_below and has_subtitle:
                        header_bottom = next_row

            return header_bottom, no_col, nim_col, nama_col, praktikum_cols, praktikum_titles

    return None


def _read_class_info(ws: Worksheet, header_bottom: int) -> dict[str, str]:
    """Baca pasangan kunci:nilai info kelas di atas baris header (mis. B1:C5)."""
    info: dict[str, str] = {}
    upper = min(max(header_bottom - 1, 0), 6)
    for r in range(1, upper + 1):
        label = _norm_text(ws.cell(row=r, column=2).value)
        value = _norm_text(ws.cell(row=r, column=3).value)
        if label and value and label.lower() != "nim":
            info[label] = value
    return info


def _is_summary_row(ws: Worksheet, row: int, check_cols: list[int]) -> bool:
    for c in check_cols:
        text = _norm_text(ws.cell(row=row, column=c).value).lower()
        if any(marker in text for marker in _SUMMARY_ROW_MARKERS):
            return True
    return False


def _validate_students(students: list[StudentRow]) -> list[ValidationIssue]:
    """Validasi roster tanpa menghapus atau mengubah baris (FR-13)."""
    issues: list[ValidationIssue] = []
    seen_nim: dict[str, list[int]] = {}

    for student in students:
        nim = student.nim
        nama_clean = student.nama.strip()

        if not nim:
            issues.append(
                ValidationIssue(
                    kode="nim_kosong",
                    pesan=f"Baris {student.row_index}: NIM kosong.",
                    row_index=student.row_index,
                    nim=None,
                )
            )
        else:
            seen_nim.setdefault(nim, []).append(student.row_index)
            if not _NIM_PATTERN.match(nim):
                issues.append(
                    ValidationIssue(
                        kode="nim_bukan_12_digit",
                        pesan=(
                            f"Baris {student.row_index}: NIM '{nim}' bukan 12 digit angka."
                        ),
                        row_index=student.row_index,
                        nim=nim,
                    )
                )

        if not nama_clean:
            issues.append(
                ValidationIssue(
                    kode="nama_kosong",
                    pesan=(
                        f"Baris {student.row_index}: Nama Mahasiswa kosong"
                        + (f" (NIM: {nim})." if nim else ".")
                    ),
                    row_index=student.row_index,
                    nim=nim or None,
                )
            )

    for nim, rows in seen_nim.items():
        if len(rows) > 1:
            row_list = ", ".join(str(r) for r in rows)
            issues.append(
                ValidationIssue(
                    kode="nim_ganda",
                    pesan=f"NIM ganda '{nim}' ditemukan pada baris {row_list}.",
                    row_index=rows[0],
                    nim=nim,
                )
            )

    return issues


def parse_excel_bytes(data: bytes) -> ParsedExcel:
    """Baca dan validasi berkas Excel penilaian (.xlsx) dari bytes.

    Workbook asli dibuka dengan data_only=False agar tidak merusak rumus pada
    pengecekan lanjutan. Nilai awal (FR-15) dibaca dari salinan data_only=True.
    """
    if not data:
        raise ExcelParseError("Berkas Excel kosong. Unggah berkas .xlsx yang valid.")

    try:
        wb = load_workbook(io.BytesIO(data), data_only=False)
    except Exception as exc:
        raise ExcelParseError(
            "Berkas tidak dapat dibuka sebagai Excel (.xlsx). "
            "Pastikan berkas tidak rusak dan berformat .xlsx."
        ) from exc

    try:
        # Prioritaskan sheet 'Nilai Praktikum' (tidak peka huruf besar/kecil).
        target_ws: Worksheet | None = None
        for name in wb.sheetnames:
            if name.strip().lower() == DEFAULT_SHEET_NAME.lower():
                target_ws = wb[name]
                break

        found_header = None
        if target_ws is not None:
            found_header = _find_header_in_sheet(target_ws)
            if found_header is None:
                raise ExcelParseError(
                    f"Sheet '{target_ws.title}' ditemukan, tetapi kolom wajib "
                    "'NIM' dan 'Nama Mahasiswa' tidak ditemukan pada 25 baris pertama."
                )
        else:
            # Fallback: cari sheet pertama yang memuat kolom NIM dan Nama Mahasiswa.
            for name in wb.sheetnames:
                ws = wb[name]
                candidate = _find_header_in_sheet(ws)
                if candidate is not None:
                    target_ws = ws
                    found_header = candidate
                    break

            if target_ws is None or found_header is None:
                available = ", ".join(wb.sheetnames) if wb.sheetnames else "(kosong)"
                raise ExcelParseError(
                    f"Sheet '{DEFAULT_SHEET_NAME}' maupun kolom wajib 'NIM' dan "
                    f"'Nama Mahasiswa' tidak ditemukan. Sheet yang tersedia: {available}."
                )

        header_bottom, no_col, nim_col, nama_col, praktikum_cols, praktikum_titles = found_header
        if not praktikum_cols:
            raise ExcelParseError(
                f"Kolom praktikum dengan pola judul 'Praktikum N' tidak ditemukan "
                f"pada sheet '{target_ws.title}'."
            )

        data_start_row = header_bottom + 1
        max_row = target_ws.max_row or 0
        check_summary_cols = [c for c in (no_col, nim_col, nama_col) if c is not None]

        students: list[StudentRow] = []
        data_end_row = data_start_row - 1

        for r in range(data_start_row, max_row + 1):
            if _is_summary_row(target_ws, r, check_summary_cols):
                break

            raw_no = target_ws.cell(row=r, column=no_col).value if no_col else None
            raw_nim = target_ws.cell(row=r, column=nim_col).value
            raw_nama = target_ws.cell(row=r, column=nama_col).value

            nim_text = _format_nim(raw_nim)
            nama_text = _format_nama(raw_nama)

            # Lewati baris yang benar-benar kosong di No, NIM, dan Nama.
            if raw_no is None and nim_text == "" and nama_text.strip() == "":
                continue

            students.append(
                StudentRow(
                    no=raw_no if raw_no is not None else len(students) + 1,
                    nim=nim_text,
                    nama=nama_text,
                    row_index=r,
                )
            )
            data_end_row = r

        if not students:
            raise ExcelParseError(
                f"Header ditemukan pada baris {header_bottom} di sheet "
                f"'{target_ws.title}', tetapi tidak ada baris data mahasiswa yang terbaca."
            )

        class_info = _read_class_info(target_ws, header_bottom)
        warnings = _validate_students(students)
        sheet_name = target_ws.title
    finally:
        wb.close()

    initial_scores = _read_initial_scores(data, sheet_name, students, praktikum_cols)

    return ParsedExcel(
        sheet_name=sheet_name,
        class_info=class_info,
        header_row=header_bottom,
        data_start_row=data_start_row,
        data_end_row=data_end_row,
        no_col=no_col,
        nim_col=nim_col,
        nama_col=nama_col,
        praktikum_cols=praktikum_cols,
        praktikum_titles=praktikum_titles,
        students=students,
        warnings=warnings,
        initial_scores=initial_scores,
    )


def _read_initial_scores(
    data: bytes,
    sheet_name: str,
    students: list[StudentRow],
    praktikum_cols: dict[int, int],
) -> dict[str, dict[str, float]]:
    """Baca nilai awal numerik (FR-15) dari instance workbook terpisah (data_only=True)."""
    scores: dict[str, dict[str, float]] = {}
    wb_val = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    try:
        ws_val = wb_val[sheet_name]
        row_map = {s.row_index: s.nim for s in students if s.nim}
        if not row_map:
            return scores

        min_row = min(row_map.keys())
        max_row = max(row_map.keys())
        max_col = max(praktikum_cols.values())

        for row_idx, values in enumerate(
            ws_val.iter_rows(
                min_row=min_row,
                max_row=max_row,
                max_col=max_col,
                values_only=True,
            ),
            start=min_row,
        ):
            nim = row_map.get(row_idx)
            if not nim:
                continue
            for p_num, p_col in praktikum_cols.items():
                val = values[p_col - 1] if p_col - 1 < len(values) else None
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    scores.setdefault(nim, {})[str(p_num)] = float(val)
    finally:
        wb_val.close()

    return scores


def column_summary(parsed: ParsedExcel) -> list[dict[str, str]]:
    """Ringkasan kolom praktikum yang terdeteksi untuk ditampilkan di UI."""
    rows: list[dict[str, str]] = []
    for p_num in parsed.praktikum_list:
        col_idx = parsed.praktikum_cols[p_num]
        rows.append(
            {
                "Praktikum": f"Praktikum {p_num}",
                "Judul Modul": parsed.praktikum_titles.get(p_num, ""),
                "Kolom Excel": get_column_letter(col_idx),
            }
        )
    return rows
