"""Halaman 1 Setup: unggah dan validasi Excel penilaian serta pratinjau roster (T1)."""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from core.excel_io import ExcelParseError, ParsedExcel, column_summary, parse_excel_bytes


def _save_parsed_excel(
    file_bytes: bytes,
    filename: str,
    file_hash: str,
    parsed: ParsedExcel,
) -> None:
    st.session_state["excel_bytes"] = file_bytes
    st.session_state["excel_filename"] = filename
    st.session_state["excel_hash"] = file_hash
    st.session_state["excel_meta"] = {
        "sheet_name": parsed.sheet_name,
        "class_info": parsed.class_info,
        "header_row": parsed.header_row,
        "data_start_row": parsed.data_start_row,
        "data_end_row": parsed.data_end_row,
        "no_col": parsed.no_col,
        "nim_col": parsed.nim_col,
        "nama_col": parsed.nama_col,
        "praktikum_cols": parsed.praktikum_cols,
        "praktikum_titles": parsed.praktikum_titles,
        "column_summary": column_summary(parsed),
    }
    st.session_state["excel_warnings"] = [w.to_dict() for w in parsed.warnings]
    st.session_state["initial_scores"] = parsed.initial_scores
    st.session_state["roster"] = [s.to_dict() for s in parsed.students]
    st.session_state["praktikum_list"] = parsed.praktikum_list
    st.session_state["kelas"] = parsed.kode_kelas or filename
    if parsed.praktikum_list and st.session_state.get("praktikum_aktif") not in parsed.praktikum_list:
        st.session_state["praktikum_aktif"] = parsed.praktikum_list[0]


def _render_loaded_excel() -> None:
    meta = st.session_state.get("excel_meta") or {}
    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []
    warnings = st.session_state.get("excel_warnings") or []
    initial_scores = st.session_state.get("initial_scores") or {}
    filename = st.session_state.get("excel_filename") or "-"

    st.success(
        f"Berkas **{filename}** berhasil dibaca (sheet `{meta.get('sheet_name', '-')}`)."
    )

    col1, col2, col3 = st.columns(3)
    col1.metric("Jumlah mahasiswa", len(roster))
    col2.metric("Jumlah praktikum", len(praktikum_list))
    col3.metric("Peringatan validasi", len(warnings))

    class_info = meta.get("class_info") or {}
    if class_info:
        with st.expander("Info kelas dari Excel", expanded=False):
            info_df = pd.DataFrame(
                [{"Keterangan": k, "Nilai": v} for k, v in class_info.items()]
            )
            st.dataframe(info_df, hide_index=True, use_container_width=True)

    if warnings:
        st.warning(
            f"Ditemukan {len(warnings)} peringatan validasi. "
            "Data tidak dihapus atau diubah otomatis."
        )
        warn_df = pd.DataFrame(
            [
                {
                    "Baris": w.get("row") if w.get("row") is not None else "-",
                    "Jenis": w.get("kode", ""),
                    "Keterangan": w.get("pesan", ""),
                }
                for w in warnings
            ]
        )
        st.dataframe(warn_df, hide_index=True, use_container_width=True)

    tab_roster, tab_praktikum, tab_initial = st.tabs(
        ["Daftar Mahasiswa", "Kolom Praktikum", "Nilai Awal"]
    )

    with tab_roster:
        if not roster:
            st.info("Tidak ada baris mahasiswa yang terbaca.")
        else:
            roster_df = pd.DataFrame(
                [
                    {
                        "No": str(item.get("no", "")),
                        "NIM": str(item.get("nim", "")),
                        "Nama Mahasiswa": str(item.get("nama", "")),
                        "Baris Excel": int(item.get("row", 0)),
                    }
                    for item in roster
                ]
            )
            st.dataframe(
                roster_df,
                hide_index=True,
                use_container_width=True,
                column_config={
                    "NIM": st.column_config.TextColumn("NIM"),
                    "Nama Mahasiswa": st.column_config.TextColumn("Nama Mahasiswa"),
                },
            )

    with tab_praktikum:
        col_rows = meta.get("column_summary") or []
        if not col_rows:
            st.info("Tidak ada kolom praktikum yang terdeteksi.")
        else:
            st.dataframe(
                pd.DataFrame(col_rows),
                hide_index=True,
                use_container_width=True,
            )

    with tab_initial:
        if not initial_scores:
            st.info(
                "Belum ada nilai numerik pada kolom praktikum di berkas Excel sumber."
            )
        else:
            score_rows = []
            for item in roster:
                nim = str(item.get("nim", ""))
                if nim in initial_scores:
                    row: dict[str, object] = {
                        "NIM": nim,
                        "Nama Mahasiswa": str(item.get("nama", "")),
                    }
                    for p_num in praktikum_list:
                        val = initial_scores[nim].get(str(p_num))
                        row[f"P{p_num}"] = f"{val:.2f}" if val is not None else ""
                    score_rows.append(row)
            st.caption(
                f"Terdeteksi nilai awal pada {len(score_rows)} mahasiswa."
            )
            st.dataframe(
                pd.DataFrame(score_rows),
                hide_index=True,
                use_container_width=True,
                column_config={"NIM": st.column_config.TextColumn("NIM")},
            )


def render_setup_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Setup")
    st.caption("Draft tanpa arahan desain. Tahap T1: unggah dan validasi Excel penilaian.")

    st.subheader("1. Unggah Excel Penilaian")
    uploaded = st.file_uploader(
        "Pilih berkas Excel penilaian (.xlsx)",
        type=["xlsx"],
        help="Sheet 'Nilai Praktikum' dengan kolom judul NIM, Nama Mahasiswa, dan Praktikum N.",
    )

    if uploaded is not None:
        file_bytes = uploaded.getvalue()
        file_hash = hashlib.sha256(file_bytes).hexdigest()

        if file_hash != st.session_state.get("excel_hash"):
            with st.spinner("Membaca dan memvalidasi berkas Excel..."):
                try:
                    parsed = parse_excel_bytes(file_bytes)
                except ExcelParseError as exc:
                    st.error(str(exc))
                except Exception:
                    st.error(
                        "Terjadi kesalahan saat membaca berkas Excel. "
                        "Pastikan format berkas .xlsx valid dan tidak terproteksi password."
                    )
                else:
                    _save_parsed_excel(file_bytes, uploaded.name, file_hash, parsed)
                    st.rerun()

    if st.session_state.get("excel_meta") is None:
        st.info("Unggah Excel penilaian untuk memulai.")
        return

    _render_loaded_excel()


render_setup_page()
