"""Ekspor Excel penilaian, CSV rekap, laporan kemiripan, dan umpan balik teks (T5, FR-74, FR-80..FR-83)."""

from __future__ import annotations

import csv
import html
import io
import zipfile
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from core.rubric import Rubric, compute_final_score, round_score


def build_recap_rows(
    roster: list[dict[str, Any]],
    praktikum_list: list[int],
    rubric: Rubric,
    scores: dict[str, dict[str, Any]],
    initial_scores: dict[str, dict[str, float]] | None = None,
    similarity_status_by_nim: dict[str, str] | None = None,
    submitted_nims_by_praktikum: dict[str, set[str]] | None = None,
    include_ungraded_praktikum: bool = True,
) -> list[dict[str, Any]]:
    """Bangun baris rekap lengkap per mahasiswa untuk tabel UI dan ekspor.

    Bila include_ungraded_praktikum=False, praktikum yang belum memiliki submission
    maupun nilai satu pun (mis. modul minggu mendatang) dikeluarkan dari pembagi.
    """
    rows: list[dict[str, Any]] = []
    init_map = initial_scores or {}
    sim_map = similarity_status_by_nim or {}
    sub_map = submitted_nims_by_praktikum or {}

    # Tentukan daftar praktikum aktif yang masuk pembagi nilai akhir.
    if include_ungraded_praktikum:
        denominator_praktikum = list(praktikum_list)
    else:
        denominator_praktikum = []
        for p_num in praktikum_list:
            p_key = str(p_num)
            has_sub = bool(sub_map.get(p_key))
            has_score = any(
                (isinstance(scores.get(str(s.get("nim", ""))), dict) and p_key in scores[str(s.get("nim", ""))])
                or (isinstance(init_map.get(str(s.get("nim", ""))), dict) and p_key in init_map[str(s.get("nim", ""))])
                for s in roster
            )
            if has_sub or has_score:
                denominator_praktikum.append(p_num)

    for student in roster:
        nim = str(student.get("nim", ""))
        nama = str(student.get("nama", ""))
        no = student.get("no", "")
        per_nim_scores = scores.get(nim, {}) if isinstance(scores.get(nim), dict) else {}
        per_nim_init = init_map.get(nim, {}) if isinstance(init_map.get(nim), dict) else {}

        p_scores_for_avg: dict[str, float | None] = {}
        p_display: dict[str, float | None] = {}
        graded_count = 0

        for p_num in praktikum_list:
            p_key = str(p_num)
            rec = per_nim_scores.get(p_key)
            val: float | None = None
            if isinstance(rec, dict):
                raw_score = rec.get("skor_akhir")
                if isinstance(raw_score, (int, float)):
                    val = round_score(float(raw_score))
            elif isinstance(rec, (int, float)):
                val = round_score(float(rec))
            elif p_key in per_nim_init and isinstance(per_nim_init[p_key], (int, float)):
                val = round_score(float(per_nim_init[p_key]))

            p_display[p_key] = val
            if val is not None:
                p_scores_for_avg[p_key] = val
                graded_count += 1
            else:
                p_scores_for_avg[p_key] = None

        nilai_akhir = compute_final_score(
            scores_by_praktikum=p_scores_for_avg,
            bobot_praktikum=rubric.bobot_praktikum,
            tanpa_submission=rubric.tanpa_submission,
            praktikum_list=denominator_praktikum,
        )
        huruf = rubric.get_letter_grade(nilai_akhir) if nilai_akhir is not None else "-"

        row: dict[str, Any] = {
            "No": no,
            "NIM": nim,
            "Nama Mahasiswa": nama,
            "row_index": int(student.get("row", 0)),
            "per_praktikum": p_display,
            "Jumlah Dinilai": graded_count,
            "Nilai Akhir": nilai_akhir,
            "Huruf": huruf,
            "Status Kemiripan": sim_map.get(nim, "Wajar / Belum dicek"),
        }
        rows.append(row)

    return rows


def export_excel_bytes(
    original_excel_bytes: bytes,
    excel_meta: dict[str, Any],
    recap_rows: list[dict[str, Any]],
    praktikum_list: list[int],
) -> bytes:
    """Isi ulang Excel asli tanpa merusak rumus P–S, NIM, nama, dan format (FR-80, AC-06).

    Menambahkan/memperbarui sheet 'Rekap Akhir' sesuai SRS bagian 6.3.
    """
    if not original_excel_bytes:
        raise ValueError(
            "Berkas Excel asli tidak tersedia di sesi ini. "
            "Unggah ulang berkas Excel di halaman 1. Setup sebelum mengekspor."
        )

    wb = load_workbook(io.BytesIO(original_excel_bytes), data_only=False)
    try:
        sheet_name = excel_meta.get("sheet_name", "Nilai Praktikum")
        if sheet_name not in wb.sheetnames:
            raise ValueError(f"Sheet '{sheet_name}' tidak ditemukan pada berkas Excel asli.")

        ws = wb[sheet_name]
        praktikum_cols: dict[int, int] = {
            int(k): int(v) for k, v in (excel_meta.get("praktikum_cols") or {}).items()
        }

        for row in recap_rows:
            r_idx = int(row.get("row_index", 0))
            if r_idx <= 0:
                continue
            p_map: dict[str, float | None] = row.get("per_praktikum") or {}
            for p_num in praktikum_list:
                col_idx = praktikum_cols.get(int(p_num))
                if not col_idx:
                    continue
                val = p_map.get(str(p_num))
                if val is not None:
                    cell = ws.cell(row=r_idx, column=col_idx)
                    cell.value = round_score(float(val))
                    cell.number_format = "0.00"

        # Tambah atau ganti sheet 'Rekap Akhir'
        rekap_name = "Rekap Akhir"
        if rekap_name in wb.sheetnames:
            del wb[rekap_name]
        ws_rekap = wb.create_sheet(title=rekap_name)

        headers = [
            "No",
            "NIM",
            "Nama Mahasiswa",
            "Nilai Akhir Berbobot",
            "Huruf",
            "Jumlah Praktikum Dinilai",
            "Status Kemiripan Tertinggi",
        ]
        header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
        for col_idx, text in enumerate(headers, start=1):
            c = ws_rekap.cell(row=1, column=col_idx, value=text)
            c.font = Font(bold=True)
            c.fill = header_fill
            c.alignment = Alignment(horizontal="center", vertical="center")

        for r_offset, row in enumerate(recap_rows, start=2):
            ws_rekap.cell(row=r_offset, column=1, value=row.get("No"))
            nim_cell = ws_rekap.cell(row=r_offset, column=2, value=str(row.get("NIM", "")))
            nim_cell.number_format = "@"
            ws_rekap.cell(row=r_offset, column=3, value=str(row.get("Nama Mahasiswa", "")))
            final_val = row.get("Nilai Akhir")
            val_cell = ws_rekap.cell(
                row=r_offset,
                column=4,
                value=round_score(float(final_val)) if final_val is not None else None,
            )
            if final_val is not None:
                val_cell.number_format = "0.00"
            ws_rekap.cell(row=r_offset, column=5, value=row.get("Huruf", "-"))
            ws_rekap.cell(row=r_offset, column=6, value=int(row.get("Jumlah Dinilai", 0)))
            ws_rekap.cell(row=r_offset, column=7, value=row.get("Status Kemiripan", "-"))

        widths = [6, 16, 30, 22, 8, 24, 26]
        for idx, width in enumerate(widths, start=1):
            ws_rekap.column_dimensions[chr(64 + idx)].width = width

        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()
    finally:
        wb.close()


def export_recap_csv(
    recap_rows: list[dict[str, Any]],
    praktikum_list: list[int],
) -> bytes:
    """Ekspor rekap penilaian sebagai CSV UTF-8 dengan BOM agar rapi di Excel (FR-81)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["No", "NIM", "Nama Mahasiswa"]
    header.extend([f"Praktikum {p}" for p in praktikum_list])
    header.extend(["Jumlah Dinilai", "Nilai Akhir", "Huruf", "Status Kemiripan"])
    writer.writerow(header)

    for row in recap_rows:
        p_map = row.get("per_praktikum") or {}
        line: list[Any] = [row.get("No", ""), str(row.get("NIM", "")), str(row.get("Nama Mahasiswa", ""))]
        for p in praktikum_list:
            v = p_map.get(str(p))
            line.append(f"{v:.2f}" if v is not None else "")
        final_v = row.get("Nilai Akhir")
        line.extend(
            [
                row.get("Jumlah Dinilai", 0),
                f"{final_v:.2f}" if final_v is not None else "",
                row.get("Huruf", "-"),
                row.get("Status Kemiripan", "-"),
            ]
        )
        writer.writerow(line)

    return buf.getvalue().encode("utf-8-sig")


def export_feedback_zip(
    recap_rows: list[dict[str, Any]],
    praktikum_list: list[int],
    scores: dict[str, dict[str, Any]],
    kelas: str,
) -> bytes:
    """Buat bundel ZIP berisi umpan balik teks per mahasiswa (FR-83)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for row in recap_rows:
            nim = str(row.get("NIM", ""))
            nama = str(row.get("Nama Mahasiswa", ""))
            lines = [
                f"Umpan Balik Penilaian Praktikum - {kelas}",
                f"NIM  : {nim}",
                f"Nama : {nama}",
                "-" * 50,
            ]
            per_nim = scores.get(nim, {}) if isinstance(scores.get(nim), dict) else {}
            p_map = row.get("per_praktikum") or {}
            for p in praktikum_list:
                p_key = str(p)
                val = p_map.get(p_key)
                rec = per_nim.get(p_key) if isinstance(per_nim.get(p_key), dict) else {}
                catatan = str(rec.get("catatan", "")).strip()
                skor_str = f"{val:.2f}" if val is not None else "Belum dinilai"
                lines.append(f"Praktikum {p}: {skor_str}")
                if catatan:
                    lines.append(f"  Catatan: {catatan}")
            lines.append("-" * 50)
            final_v = row.get("Nilai Akhir")
            lines.append(f"Nilai Akhir Berbobot: {f'{final_v:.2f}' if final_v is not None else '-'}")
            lines.append(f"Nilai Huruf         : {row.get('Huruf', '-')}")
            zf.writestr(f"{nim}_umpan_balik.txt", "\n".join(lines).encode("utf-8"))
    return buf.getvalue()


def export_similarity_excel(
    pairs: list[dict[str, Any]],
    praktikum: int | str,
) -> bytes:
    """Ekspor laporan kemiripan ke .xlsx (FR-74)."""
    wb = Workbook()
    ws = wb.active
    ws.title = f"Kemiripan P{praktikum}"

    ws.cell(
        row=1,
        column=1,
        value="PERINGATAN: Skor kemiripan adalah indikasi awal, bukan bukti plagiarisme.",
    ).font = Font(bold=True)

    headers = [
        "NIM A",
        "Nama A",
        "NIM B",
        "Nama B",
        "Skor Kode (%)",
        "Skor Laporan (%)",
        "Status Ambang",
        "Penandaan Asprak",
        "Catatan",
    ]
    for col_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=col_idx, value=h)
        c.font = Font(bold=True)

    for r_idx, p in enumerate(pairs, start=4):
        c_a = ws.cell(row=r_idx, column=1, value=str(p.get("nim_a", "")))
        c_a.number_format = "@"
        ws.cell(row=r_idx, column=2, value=str(p.get("nama_a", "")))
        c_b = ws.cell(row=r_idx, column=3, value=str(p.get("nim_b", "")))
        c_b.number_format = "@"
        ws.cell(row=r_idx, column=4, value=str(p.get("nama_b", "")))
        ws.cell(row=r_idx, column=5, value=round_score(float(p.get("skor_kode", 0.0))))
        rep_val = p.get("skor_laporan")
        ws.cell(
            row=r_idx,
            column=6,
            value=round_score(float(rep_val)) if rep_val is not None else None,
        )
        ws.cell(row=r_idx, column=7, value=str(p.get("status_ambang", "")))
        ws.cell(row=r_idx, column=8, value=str(p.get("label", "")))
        ws.cell(row=r_idx, column=9, value=str(p.get("catatan", "")))

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def export_similarity_html(
    pairs: list[dict[str, Any]],
    praktikum: int | str,
    kelas: str,
) -> bytes:
    """Ekspor laporan kemiripan standalone HTML yang aman dari XSS (FR-74)."""
    row_html: list[str] = []
    for p in pairs:
        rep_val = p.get("skor_laporan")
        rep_str = f"{float(rep_val):.2f}%" if rep_val is not None else "-"
        row_html.append(
            "<tr>"
            f"<td>{html.escape(str(p.get('nim_a', '')))}</td>"
            f"<td>{html.escape(str(p.get('nama_a', '')))}</td>"
            f"<td>{html.escape(str(p.get('nim_b', '')))}</td>"
            f"<td>{html.escape(str(p.get('nama_b', '')))}</td>"
            f"<td>{float(p.get('skor_kode', 0.0)):.2f}%</td>"
            f"<td>{rep_str}</td>"
            f"<td>{html.escape(str(p.get('status_ambang', '')))}</td>"
            f"<td>{html.escape(str(p.get('label', '')))}</td>"
            f"<td>{html.escape(str(p.get('catatan', '')))}</td>"
            "</tr>"
        )

    doc = f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<title>Laporan Kemiripan Praktikum {html.escape(str(praktikum))}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 24px; color: #1f2937; }}
  .notice {{ padding: 12px 16px; border: 1px solid #d97706; background: #fffbeb; margin-bottom: 16px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
  th, td {{ border: 1px solid #d1d5db; padding: 8px; text-align: left; }}
  th {{ background: #f3f4f6; }}
</style>
</head>
<body>
<h1>Laporan Kemiripan: {html.escape(str(kelas))} - Praktikum {html.escape(str(praktikum))}</h1>
<div class="notice"><strong>Penafian:</strong> Skor kemiripan hanyalah indikasi awal, bukan bukti plagiarisme. Keputusan ada pada asisten praktikum setelah memeriksa bukti secara langsung.</div>
<table>
<thead>
<tr>
<th>NIM A</th><th>Nama A</th><th>NIM B</th><th>Nama B</th>
<th>Skor Kode</th><th>Skor Laporan</th><th>Status Ambang</th><th>Penandaan</th><th>Catatan</th>
</tr>
</thead>
<tbody>
{''.join(row_html)}
</tbody>
</table>
</body>
</html>
"""
    return doc.encode("utf-8")
