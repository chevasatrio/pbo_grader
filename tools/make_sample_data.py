"""Generator data contoh palsu untuk pengujian lokal PBO Grader (SRS bagian 10).

Tidak menggunakan data mahasiswa nyata. Hasil disimpan di sample_data/ yang
diabaikan oleh .gitignore.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PRAKTIKUM_MODULS: list[tuple[int, str]] = [
    (2, "Pengenalan Java dan NetBeans"),
    (3, "Class dan Object"),
    (4, "Encapsulation"),
    (5, "Inheritance"),
    (6, "Polymorphism"),
    (7, "Abstract Class dan Interface"),
    (9, "Collection dan Generics"),
    (10, "Exception Handling"),
    (11, "GUI Swing Dasar"),
    (12, "Koneksi Basis Data"),
    (13, "CRUD JDBC"),
    (14, "PreparedStatement dan Keamanan"),
]


def build_sample_excel(
    output_path: Path,
    student_count: int = 36,
    prefill_scores: dict[tuple[int, int], float] | None = None,
) -> Path:
    """Buat berkas Excel penilaian contoh sesuai struktur SRS bagian 2.1.

    prefill_scores: mapping (index_mahasiswa_1_based, nomor_praktikum) -> nilai.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Nilai Praktikum"

    info_rows = [
        ("Mata Kuliah", "Pemrograman Berorientasi Objek (CONTOH)"),
        ("Kode Kelas", "CONTOH-01"),
        ("Program Studi", "S1 Sains Data (CONTOH)"),
        ("Semester/TA", "Ganjil 2026/2027"),
        ("Ruang", "LAB-CONTOH"),
    ]
    for idx, (label, value) in enumerate(info_rows, start=1):
        ws.cell(row=idx, column=2, value=label).font = Font(bold=True)
        ws.cell(row=idx, column=3, value=value)

    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    input_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Kolom A-C di-merge baris 7 dan 8.
    for col_idx, text in ((1, "No"), (2, "NIM"), (3, "Nama Mahasiswa")):
        cell = ws.cell(row=7, column=col_idx, value=text)
        ws.merge_cells(start_row=7, start_column=col_idx, end_row=8, end_column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
        ws.cell(row=8, column=col_idx).border = border

    # Kolom D-O: 12 praktikum (Modul 8 tidak ada karena UTS).
    for offset, (num, title) in enumerate(PRAKTIKUM_MODULS):
        col_idx = 4 + offset
        top = ws.cell(row=7, column=col_idx, value=f"Praktikum {num}")
        sub = ws.cell(row=8, column=col_idx, value=title)
        top.font = Font(bold=True)
        top.fill = header_fill
        top.alignment = Alignment(horizontal="center", vertical="center")
        top.border = border
        sub.fill = header_fill
        sub.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sub.border = border

    # Kolom P-S: kolom hitung berisi rumus asli.
    summary_headers = [
        (16, "Jumlah Dinilai"),
        (17, "Total"),
        (18, "Rata-rata (Dinilai)"),
        (19, "Rata-rata (12 Praktikum)"),
    ]
    for col_idx, text in summary_headers:
        cell = ws.cell(row=7, column=col_idx, value=text)
        ws.merge_cells(start_row=7, start_column=col_idx, end_row=8, end_column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.cell(row=8, column=col_idx).border = border

    start_row = 9
    for i in range(1, student_count + 1):
        r = start_row + i - 1
        nim = f"900000000{i:03d}"
        nama = f"Mahasiswa Contoh {i:02d}"

        c_no = ws.cell(row=r, column=1, value=i)
        c_nim = ws.cell(row=r, column=2, value=nim)
        c_nim.number_format = "@"
        c_nama = ws.cell(row=r, column=3, value=nama)
        for c in (c_no, c_nim, c_nama):
            c.border = border

        for offset, (p_num, _title) in enumerate(PRAKTIKUM_MODULS):
            col_idx = 4 + offset
            cell = ws.cell(row=r, column=col_idx)
            cell.fill = input_fill
            cell.border = border
            cell.number_format = "0.00"
            if prefill_scores and (i, p_num) in prefill_scores:
                cell.value = prefill_scores[(i, p_num)]

        ws.cell(row=r, column=16, value=f"=COUNT(D{r}:O{r})").border = border
        ws.cell(row=r, column=17, value=f"=SUM(D{r}:O{r})").border = border
        ws.cell(row=r, column=18, value=f"=IFERROR(AVERAGE(D{r}:O{r}),0)").border = border
        ws.cell(row=r, column=19, value=f"=SUM(D{r}:O{r})/12").border = border

    end_row = start_row + student_count - 1
    avg_row = end_row + 1
    ws.merge_cells(start_row=avg_row, start_column=1, end_row=avg_row, end_column=3)
    ws.cell(row=avg_row, column=1, value="Rata-rata kelas").font = Font(bold=True)
    for col_idx in range(4, 20):
        col_letter = get_column_letter(col_idx)
        cell = ws.cell(
            row=avg_row,
            column=col_idx,
            value=f"=IFERROR(AVERAGE({col_letter}{start_row}:{col_letter}{end_row}),0)",
        )
        cell.font = Font(bold=True)
        cell.number_format = "0.00"
        cell.border = border

    # Atur lebar kolom agar nyaman dibaca di Excel.
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 28
    for col_idx in range(4, 20):
        ws.column_dimensions[get_column_letter(col_idx)].width = 15

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    wb.close()
    return output_path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    excel_path = root / "sample_data" / "contoh_nilai_praktikum.xlsx"
    build_sample_excel(excel_path, student_count=36)
    print(f"Berhasil membuat Excel contoh: {excel_path}")


if __name__ == "__main__":
    main()
