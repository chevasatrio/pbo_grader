"""Halaman 5 Rekap & Ekspor: statistik, grafik, kartu mahasiswa, dan ekspor berkas (T4 & T5)."""

from __future__ import annotations

import statistics
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from core.export import (
    build_recap_rows,
    export_excel_bytes,
    export_feedback_zip,
    export_recap_csv,
)
from core.matching import get_active_submissions_by_nim
from core.rubric import DEFAULT_PRAKTIKUM_LIST, Rubric, RubricValidationError, default_rubric
from core.state import export_session_json


def _get_rubric() -> Rubric:
    kelas = st.session_state.get("kelas") or "SS1DS-04-REG-01"
    praktikum_list = st.session_state.get("praktikum_list") or DEFAULT_PRAKTIKUM_LIST
    raw = st.session_state.get("rubric")
    if isinstance(raw, dict):
        try:
            return Rubric.from_dict(raw)
        except RubricValidationError:
            pass
    return default_rubric(kelas=kelas, praktikum_list=praktikum_list)


def _compute_highest_similarity_status(roster: list[dict[str, Any]]) -> dict[str, str]:
    rank = {
        "Terbukti": 5,
        "Perlu ditindaklanjuti": 4,
        "Sangat mirip": 3,
        "Perlu ditinjau": 2,
        "Wajar": 1,
        "Wajar / Belum dicek": 0,
    }
    best: dict[str, str] = {str(s["nim"]): "Wajar / Belum dicek" for s in roster if s.get("nim")}
    sim_store = st.session_state.get("similarity_results") or {}
    labels_store = st.session_state.get("similarity_labels") or {}

    for p_key, res in sim_store.items():
        p_labels = labels_store.get(p_key) or {}
        for pair in res.get("pairs") or []:
            pk = pair.get("pair_key", "")
            manual_lbl = (p_labels.get(pk) or {}).get("label") or pair.get("label", "Belum ditinjau")
            if manual_lbl in ("Terbukti", "Perlu ditindaklanjuti", "Wajar"):
                candidate = manual_lbl
            elif pair.get("status_ambang") in ("Sangat mirip", "Perlu ditinjau"):
                candidate = str(pair["status_ambang"])
            else:
                continue
            for nim in (str(pair["nim_a"]), str(pair["nim_b"])):
                if rank.get(candidate, 0) > rank.get(best.get(nim, ""), 0):
                    best[nim] = candidate
    return best


def render_recap_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Rekap & Ekspor")
    st.caption("Draft tanpa arahan desain. Ringkasan nilai akhir, statistik, dan ekspor Excel.")

    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []
    if not roster or not praktikum_list:
        st.info("Roster belum dimuat. Unggah Excel penilaian di halaman **1. Setup** terlebih dahulu.")
        return

    rubric = _get_rubric()
    scores_store = st.session_state.get("scores") or {}
    initial_scores = st.session_state.get("initial_scores") or {}
    sim_status_map = _compute_highest_similarity_status(roster)

    sub_map: dict[str, set[str]] = {}
    for p_key, pack in (st.session_state.get("submissions") or {}).items():
        sub_map[p_key] = set(get_active_submissions_by_nim(pack.get("entries") or []).keys())

    only_active_p = st.checkbox(
        "Hitung pembagi nilai akhir hanya dari praktikum yang sudah memiliki submission / nilai",
        value=True,
        help=(
            "Mencegah praktikum minggu mendatang (yang ZIP-nya belum diunggah) dihitung 0 "
            "saat mode tanpa submission diatur ke 'Dinilai 0'."
        ),
        key="recap_only_active_praktikum",
    )

    recap_rows = build_recap_rows(
        roster=roster,
        praktikum_list=praktikum_list,
        rubric=rubric,
        scores=scores_store,
        initial_scores=initial_scores,
        similarity_status_by_nim=sim_status_map,
        submitted_nims_by_praktikum=sub_map,
        include_ungraded_praktikum=not only_active_p,
    )

    active_p_count = sum(
        1
        for p in praktikum_list
        if sub_map.get(str(p))
        or any(
            (isinstance(scores_store.get(str(s.get("nim", ""))), dict) and str(p) in scores_store[str(s.get("nim", ""))])
            or (isinstance(initial_scores.get(str(s.get("nim", ""))), dict) and str(p) in initial_scores[str(s.get("nim", ""))])
            for s in roster
        )
    )
    if only_active_p:
        st.caption(
            f"Pembagi nilai akhir memakai **{active_p_count}** praktikum aktif "
            f"(dari {len(praktikum_list)} praktikum di Excel), mode tanpa submission: **{rubric.tanpa_submission}**."
        )
    else:
        st.caption(
            f"Pembagi nilai akhir memakai seluruh **{len(praktikum_list)}** praktikum di Excel, "
            f"mode tanpa submission: **{rubric.tanpa_submission}**."
        )

    any_scores = any(r["Jumlah Dinilai"] > 0 for r in recap_rows)
    if not any_scores:
        st.info("Belum ada nilai yang tersimpan.")

    valid_finals = [float(r["Nilai Akhir"]) for r in recap_rows if r["Nilai Akhir"] is not None]

    if valid_finals:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Rata-rata", f"{statistics.mean(valid_finals):.2f}")
        m2.metric("Median", f"{statistics.median(valid_finals):.2f}")
        m3.metric("Tertinggi", f"{max(valid_finals):.2f}")
        m4.metric("Terendah", f"{min(valid_finals):.2f}")

    tab_table, tab_chart, tab_card, tab_export = st.tabs(
        ["Tabel Rekap", "Statistik & Grafik", "Kartu Mahasiswa", "Ekspor"]
    )

    with tab_table:
        f_col1, f_col2, f_col3 = st.columns([2, 1, 1.3])
        search_q = f_col1.text_input("Cari NIM atau Nama", value="", key="recap_search").strip().lower()
        huruf_opts = sorted({r["Huruf"] for r in recap_rows})
        sim_opts = sorted({r["Status Kemiripan"] for r in recap_rows})
        selected_huruf = f_col2.multiselect("Filter Huruf", options=huruf_opts, key="recap_filter_huruf")
        selected_sim = f_col3.multiselect("Filter Status Kemiripan", options=sim_opts, key="recap_filter_sim")

        table_data = []
        for r in recap_rows:
            if search_q and search_q not in r["NIM"].lower() and search_q not in r["Nama Mahasiswa"].lower():
                continue
            if selected_huruf and r["Huruf"] not in selected_huruf:
                continue
            if selected_sim and r["Status Kemiripan"] not in selected_sim:
                continue
            item: dict[str, Any] = {
                "No": str(r["No"]),
                "NIM": r["NIM"],
                "Nama Mahasiswa": r["Nama Mahasiswa"],
            }
            for p in praktikum_list:
                v = r["per_praktikum"].get(str(p))
                item[f"P{p}"] = round(v, 2) if v is not None else None
            item["Dinilai"] = r["Jumlah Dinilai"]
            item["Nilai Akhir"] = round(r["Nilai Akhir"], 2) if r["Nilai Akhir"] is not None else None
            item["Huruf"] = r["Huruf"]
            item["Kemiripan"] = r["Status Kemiripan"]
            table_data.append(item)

        if not table_data:
            st.info("Tidak ada mahasiswa yang cocok dengan pencarian.")
        else:
            st.dataframe(
                pd.DataFrame(table_data),
                hide_index=True,
                width="stretch",
                column_config={"NIM": st.column_config.TextColumn("NIM")},
            )

    with tab_chart:
        if not valid_finals:
            st.info("Belum ada nilai yang cukup untuk menampilkan grafik.")
        else:
            c_left, c_right = st.columns(2)
            with c_left:
                st.subheader("Histogram Sebaran Nilai Akhir")
                hist_df = pd.DataFrame({"Nilai Akhir": valid_finals})
                hist_chart = (
                    alt.Chart(hist_df)
                    .mark_bar()
                    .encode(
                        x=alt.X("Nilai Akhir:Q", bin=alt.Bin(step=10), title="Rentang Nilai"),
                        y=alt.Y("count():Q", title="Jumlah Mahasiswa"),
                    )
                    .properties(height=300)
                )
                st.altair_chart(hist_chart, width="stretch")

            with c_right:
                st.subheader("Rata-rata Per Praktikum")
                p_stats = []
                for p in praktikum_list:
                    vals = [
                        float(r["per_praktikum"][str(p)])
                        for r in recap_rows
                        if r["per_praktikum"].get(str(p)) is not None
                    ]
                    if vals:
                        p_stats.append(
                            {
                                "Praktikum": f"P{p}",
                                "Rata-rata": round(statistics.mean(vals), 2),
                                "Median": round(statistics.median(vals), 2),
                                "Tertinggi": round(max(vals), 2),
                                "Terendah": round(min(vals), 2),
                                "Jumlah": len(vals),
                            }
                        )
                if p_stats:
                    bar_chart = (
                        alt.Chart(pd.DataFrame(p_stats))
                        .mark_bar()
                        .encode(
                            x=alt.X("Praktikum:N", sort=[f"P{p}" for p in praktikum_list]),
                            y=alt.Y("Rata-rata:Q", scale=alt.Scale(domain=[0, 100])),
                            tooltip=["Praktikum", "Rata-rata", "Median", "Tertinggi", "Terendah", "Jumlah"],
                        )
                        .properties(height=300)
                    )
                    st.altair_chart(bar_chart, width="stretch")
                else:
                    st.info("Belum ada nilai per praktikum.")

            st.subheader("Sebaran Nilai Huruf")
            grade_counts: dict[str, int] = {}
            for r in recap_rows:
                h = r["Huruf"]
                if h != "-":
                    grade_counts[h] = grade_counts.get(h, 0) + 1
            if grade_counts:
                grade_df = pd.DataFrame(
                    [{"Huruf": k, "Jumlah": v} for k, v in sorted(grade_counts.items())]
                )
                st.dataframe(grade_df, hide_index=True, width="stretch")

    with tab_card:
        nim_list = [r["NIM"] for r in recap_rows]
        name_lookup = {r["NIM"]: r["Nama Mahasiswa"] for r in recap_rows}
        chosen_nim = st.selectbox(
            "Pilih mahasiswa",
            options=nim_list,
            format_func=lambda n: f"{n} - {name_lookup[n]}",
            key="card_nim_select",
        )
        card_row = next(r for r in recap_rows if r["NIM"] == chosen_nim)
        cm1, cm2, cm3 = st.columns(3)
        cm1.metric(
            "Nilai Akhir",
            f"{card_row['Nilai Akhir']:.2f}" if card_row["Nilai Akhir"] is not None else "-",
        )
        cm2.metric("Nilai Huruf", card_row["Huruf"])
        cm3.metric("Status Kemiripan", card_row["Status Kemiripan"])

        per_nim_scores = scores_store.get(chosen_nim) or {}
        detail_rows = []
        for p in praktikum_list:
            p_key = str(p)
            val = card_row["per_praktikum"].get(p_key)
            rec = per_nim_scores.get(p_key) if isinstance(per_nim_scores.get(p_key), dict) else {}
            detail_rows.append(
                {
                    "Praktikum": f"Praktikum {p}",
                    "Skor Akhir": f"{val:.2f}" if val is not None else "-",
                    "Sumber": rec.get("sumber", "-") if rec else "-",
                    "Hari Telat": rec.get("hari_terlambat", 0) if rec else "-",
                    "Denda (%)": f"{float(rec.get('denda_persen', 0.0)):.2f}" if rec else "-",
                    "Penyesuaian (%)": f"{float(rec.get('penyesuaian_persen', 0.0)):.2f}" if rec else "-",
                    "Catatan": rec.get("catatan", "") if rec else "",
                }
            )
        st.dataframe(pd.DataFrame(detail_rows), hide_index=True, width="stretch")

        # FR-54: Tampilkan rincian nilai per komponen bila tersedia.
        comp_rows = []
        for p in praktikum_list:
            p_key = str(p)
            rec = per_nim_scores.get(p_key) if isinstance(per_nim_scores.get(p_key), dict) else {}
            nilai_komp = rec.get("nilai_komponen") or {}
            rincian_auto = rec.get("rincian_otomatis") or {}
            for komp_nama, komp_skor in nilai_komp.items():
                info = rincian_auto.get(komp_nama) or {}
                comp_rows.append(
                    {
                        "Praktikum": f"P{p}",
                        "Komponen": komp_nama,
                        "Nilai": f"{float(komp_skor):.2f}",
                        "Alasan": info.get("alasan", "-"),
                    }
                )
        if comp_rows:
            with st.expander("Rincian nilai per komponen", expanded=False):
                st.dataframe(pd.DataFrame(comp_rows), hide_index=True, width="stretch")

    with tab_export:
        kelas = st.session_state.get("kelas") or "Kelas"
        excel_bytes = st.session_state.get("excel_bytes")
        excel_meta = st.session_state.get("excel_meta") or {}

        st.subheader("1. Unduh Excel Penilaian (FR-80)")
        if not excel_bytes:
            st.warning(
                "Berkas Excel sumber belum tersedia di memori sesi ini "
                "(misalnya setelah memuat ulang dari JSON). Unggah kembali berkas Excel di "
                "**1. Setup** untuk mengekspor Excel dengan rumus asli terjaga."
            )
        else:
            try:
                out_xlsx = export_excel_bytes(excel_bytes, excel_meta, recap_rows, praktikum_list)
            except Exception as exc:
                st.error(f"Penulisan Excel gagal: {exc}")
            else:
                st.download_button(
                    label="Unduh Excel Penilaian (.xlsx)",
                    data=out_xlsx,
                    file_name=f"nilai_praktikum_{kelas}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )

        st.subheader("2. Unduh Rekap CSV, JSON, dan Umpan Balik")
        c1, c2, c3, c4 = st.columns(4)
        c1.download_button(
            "Rekap CSV (.csv)",
            data=export_recap_csv(recap_rows, praktikum_list),
            file_name=f"rekap_{kelas}.csv",
            mime="text/csv",
            width="stretch",
        )
        c2.download_button(
            "Indeks (JSON)",
            data=rubric.to_json().encode("utf-8"),
            file_name="indeks_penilaian.json",
            mime="application/json",
            width="stretch",
        )
        c3.download_button(
            "Sesi (JSON)",
            data=export_session_json(st.session_state).encode("utf-8"),
            file_name="pbo_grader_sesi.json",
            mime="application/json",
            width="stretch",
        )
        c4.download_button(
            "Umpan Balik (.zip)",
            data=export_feedback_zip(recap_rows, praktikum_list, scores_store, kelas),
            file_name=f"umpan_balik_{kelas}.zip",
            mime="application/zip",
            width="stretch",
        )


render_recap_page()
