"""Halaman 4 Kemiripan: analisis winnowing & TF-IDF, heatmap, klaster, dan tinjauan (T6)."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from core.export import export_similarity_excel, export_similarity_html
from core.ingest import IngestLimits, UnsafeZipError, extract_code_only_zip
from core.matching import get_active_submissions_by_nim
from core.report_text import read_text_file_safe
from core.similarity import run_similarity_analysis
from core.state import ensure_temp_dir


def _render_highlighted_code(source_text: str, matched_lines: set[int]) -> str:
    """Render kode berdampingan dengan baris cocok disorot; seluruh isi di-escape aman dari XSS."""
    lines = source_text.splitlines()
    rendered: list[str] = []
    for idx, line in enumerate(lines, start=1):
        escaped = html.escape(line) if line else " "
        if idx in matched_lines:
            rendered.append(
                f'<div style="background:#fef08a;color:#111827;padding:0 6px;">'
                f'<span style="color:#374151;display:inline-block;width:3.2em;user-select:none;">{idx}</span>'
                f"{escaped}</div>"
            )
        else:
            rendered.append(
                f'<div style="padding:0 6px;">'
                f'<span style="color:#4b5563;display:inline-block;width:3.2em;user-select:none;">{idx}</span>'
                f"{escaped}</div>"
            )
    return (
        '<pre style="font-family:monospace;font-size:12px;line-height:1.45;'
        'border:1px solid #d1d5db;border-radius:4px;overflow:auto;max-height:420px;'
        'margin:0;padding:6px 0;background:#ffffff;color:#111827;">'
        + "".join(rendered)
        + "</pre>"
    )


def render_similarity_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Kemiripan")
    st.caption("Draft tanpa arahan desain. Deteksi indikasi kemiripan kode dan laporan.")

    # Penafian wajib selalu tampil (FR-72).
    st.warning(
        "**Penafian:** Skor kemiripan hanyalah **indikasi awal**, bukan bukti plagiarisme. "
        "Tidak ada pengurangan nilai otomatis. Keputusan sepenuhnya berada pada asisten "
        "praktikum setelah memeriksa bukti secara langsung."
    )

    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []
    if not roster or not praktikum_list:
        st.info("Roster belum dimuat. Unggah Excel penilaian di halaman **1. Setup** terlebih dahulu.")
        return

    default_p = st.session_state.get("praktikum_aktif")
    default_idx = praktikum_list.index(default_p) if default_p in praktikum_list else 0
    selected_p = st.selectbox(
        "Pilih praktikum",
        options=praktikum_list,
        index=default_idx,
        format_func=lambda p: f"Praktikum {p}",
        key="sim_praktikum_select",
    )
    st.session_state["praktikum_aktif"] = selected_p
    p_key = str(selected_p)

    sub_pack = (st.session_state.get("submissions") or {}).get(p_key) or {}
    entries = sub_pack.get("entries") or []
    active_subs = get_active_submissions_by_nim(entries)
    roster_by_nim = {str(s["nim"]): s for s in roster if s.get("nim")}

    if len(active_subs) < 2:
        st.info(
            "Submission aktif yang cocok kurang dari dua mahasiswa untuk praktikum ini. "
            "Unggah ZIP dan selesaikan pencocokan di halaman **2. Submission**."
        )
        return

    # Pengaturan parameter kemiripan dari rubrik atau input pengguna.
    rubric_raw = st.session_state.get("rubric") or {}
    sim_cfg = rubric_raw.get("kemiripan") or {}

    with st.expander("Pengaturan Analisis Kemiripan", expanded=True):
        c1, c2, c3, c4 = st.columns(4)
        k_val = c1.number_input("k-gram (k)", min_value=2, max_value=20, value=int(sim_cfg.get("k", 5)), step=1)
        w_val = c2.number_input("Window (w)", min_value=1, max_value=20, value=int(sim_cfg.get("w", 4)), step=1)
        ambang_tinjau = c3.number_input(
            "Ambang Perlu ditinjau (%)",
            min_value=10.0,
            max_value=100.0,
            value=float(sim_cfg.get("ambang_tinjau", 70.0)),
            step=5.0,
        )
        ambang_mirip = c4.number_input(
            "Ambang Sangat mirip (%)",
            min_value=10.0,
            max_value=100.0,
            value=float(sim_cfg.get("ambang_mirip", 85.0)),
            step=5.0,
        )

        opt1, opt2 = st.columns(2)
        norm_id = opt1.checkbox(
            "Normalisasi nama variabel/method (FR-62)",
            value=bool(sim_cfg.get("normalisasi_identifier", True)),
        )
        ignore_str = opt2.checkbox(
            "Abaikan isi string literal",
            value=bool(sim_cfg.get("abaikan_string", False)),
        )

        baseline_zip = st.file_uploader(
            "Opsional: unggah ZIP kode baseline / contoh modul (FR-66)",
            type=["zip"],
            key=f"baseline_zip_{p_key}",
        )
        archive_zip = st.file_uploader(
            "Opsional: unggah ZIP arsip semester lalu (FR-73)",
            type=["zip"],
            key=f"archive_zip_{p_key}",
        )

    sim_store = st.session_state.setdefault("similarity_results", {})
    labels_store = st.session_state.setdefault("similarity_labels", {})
    p_labels = labels_store.setdefault(p_key, {})

    if st.button(f"Jalankan Analisis Kemiripan Praktikum {selected_p}", key=f"run_sim_{p_key}"):
        total_code_files = sum(
            len([f for f in (s.get("files") or []) if f.get("kind") == "code"])
            for s in active_subs.values()
        )
        if total_code_files == 0:
            st.error("Tidak ada berkas kode (.java, .jsp, .html, .sql) pada submission praktikum ini.")
            return

        baseline_files: list[dict[str, Any]] = []
        if baseline_zip is not None:
            try:
                base_dir = ensure_temp_dir(st.session_state) / f"baseline_{p_key}"
                b_res = extract_code_only_zip(
                    baseline_zip.getvalue(),
                    Path(base_dir),
                    limits=IngestLimits(),
                )
                for bsub in b_res.submissions:
                    baseline_files.extend([f.__dict__ for f in bsub.code_files])
            except UnsafeZipError as exc:
                st.error(f"ZIP baseline ditolak: {exc}")
                return

        archive_subs: list[dict[str, Any]] = []
        if archive_zip is not None:
            try:
                arc_dir = ensure_temp_dir(st.session_state) / f"archive_{p_key}"
                a_res = extract_code_only_zip(
                    archive_zip.getvalue(),
                    Path(arc_dir),
                    limits=IngestLimits(),
                )
                archive_subs = [s.to_dict() for s in a_res.submissions]
            except UnsafeZipError as exc:
                st.error(f"ZIP arsip ditolak: {exc}")
                return

        prog = st.progress(0.0, text="Menganalisis kemiripan antar submission...")
        try:
            result = run_similarity_analysis(
                active_submissions_by_nim=active_subs,
                roster_by_nim=roster_by_nim,
                k=int(k_val),
                w=int(w_val),
                ambang_tinjau=float(ambang_tinjau),
                ambang_mirip=float(ambang_mirip),
                normalisasi_identifier=norm_id,
                abaikan_string=ignore_str,
                baseline_files=baseline_files,
                archive_submissions=archive_subs,
                progress_callback=lambda frac: prog.progress(min(1.0, frac)),
            )
        except Exception:
            prog.empty()
            st.error("Terjadi kesalahan saat menjalankan analisis kemiripan.")
            return
        prog.empty()

        # Pertahankan label manual sebelumnya bila ada.
        for pair in result["pairs"]:
            saved = p_labels.get(pair["pair_key"])
            if saved:
                pair["label"] = saved.get("label", "Belum ditinjau")
                pair["catatan"] = saved.get("catatan", "")

        sim_store[p_key] = result
        st.success(
            f"Analisis selesai: {len(result['pairs'])} pasangan diperiksa "
            f"({result.get('baseline_kgrams', 0)} k-gram baseline dikecualikan)."
        )

    result = sim_store.get(p_key)
    if not result:
        st.info("Jalankan analisis untuk melihat hasil.")
        return

    pairs: list[dict[str, Any]] = result.get("pairs") or []
    clusters: list[list[str]] = result.get("clusters") or []
    archive_pairs: list[dict[str, Any]] = result.get("archive_pairs") or []
    nims: list[str] = result.get("nims") or []

    # Sinkronkan label manual terbaru ke daftar pairs.
    for pair in pairs:
        saved = p_labels.get(pair["pair_key"])
        if saved:
            pair["label"] = saved.get("label", "Belum ditinjau")
            pair["catatan"] = saved.get("catatan", "")

    above_review = sum(1 for p in pairs if p.get("status_ambang") in ("Perlu ditinjau", "Sangat mirip"))
    above_high = sum(1 for p in pairs if p.get("status_ambang") == "Sangat mirip")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total pasangan", len(pairs))
    m2.metric("Perlu ditinjau", above_review)
    m3.metric("Sangat mirip", above_high)
    m4.metric("Klaster terdeteksi", len(clusters))

    tab_table, tab_heat, tab_cluster, tab_compare, tab_export = st.tabs(
        ["Tabel Pasangan", "Heatmap", "Klaster", "Detail Berdampingan", "Ekspor & Arsip"]
    )

    with tab_table:
        show_only_flagged = st.checkbox(
            "Tampilkan hanya pasangan >= ambang Perlu ditinjau",
            value=False,
            key=f"sim_only_flag_{p_key}",
        )
        display_pairs = (
            [p for p in pairs if p.get("status_ambang") != "Rendah"]
            if show_only_flagged
            else pairs
        )
        if not display_pairs:
            st.info("Tidak ada pasangan di atas ambang yang dipilih.")
        else:
            df = pd.DataFrame(
                [
                    {
                        "NIM A": p["nim_a"],
                        "Nama A": p["nama_a"],
                        "NIM B": p["nim_b"],
                        "Nama B": p["nama_b"],
                        "Skor Kode (%)": f"{float(p['skor_kode']):.2f}",
                        "Skor Laporan (%)": (
                            f"{float(p['skor_laporan']):.2f}"
                            if p.get("skor_laporan") is not None
                            else "-"
                        ),
                        "Status Ambang": p["status_ambang"],
                        "Penandaan": p.get("label", "Belum ditinjau"),
                        "Catatan": p.get("catatan", ""),
                    }
                    for p in display_pairs
                ]
            )
            st.dataframe(df, hide_index=True, width="stretch")

    with tab_heat:
        if len(nims) > 45:
            st.info("Jumlah mahasiswa terlalu besar untuk heatmap ringkas; gunakan tab Tabel Pasangan.")
        else:
            heat_rows = []
            for n in nims:
                heat_rows.append({"Mahasiswa A": n, "Mahasiswa B": n, "Skor (%)": 100.0})
            for p in pairs:
                heat_rows.append({"Mahasiswa A": p["nim_a"], "Mahasiswa B": p["nim_b"], "Skor (%)": float(p["skor_kode"])})
                heat_rows.append({"Mahasiswa A": p["nim_b"], "Mahasiswa B": p["nim_a"], "Skor (%)": float(p["skor_kode"])})
            heat_df = pd.DataFrame(heat_rows)
            chart = (
                alt.Chart(heat_df)
                .mark_rect()
                .encode(
                    x=alt.X("Mahasiswa A:N", title="NIM A"),
                    y=alt.Y("Mahasiswa B:N", title="NIM B"),
                    color=alt.Color("Skor (%):Q", scale=alt.Scale(domain=[0, 100], scheme="yelloworangered")),
                    tooltip=["Mahasiswa A", "Mahasiswa B", "Skor (%)"],
                )
                .properties(height=max(280, min(640, len(nims) * 24)))
            )
            st.altair_chart(chart, width="stretch")

    with tab_cluster:
        if not clusters:
            st.info("Tidak ada klaster mahasiswa di atas ambang Perlu ditinjau.")
        else:
            for idx, group in enumerate(clusters, start=1):
                members_str = ", ".join(
                    f"{n} ({(roster_by_nim.get(n) or {}).get('nama', n)})" for n in group
                )
                st.write(f"**Klaster {idx}** ({len(group)} mahasiswa): {members_str}")

    with tab_compare:
        if not pairs:
            st.info("Tidak ada pasangan untuk dibandingkan.")
        else:
            pair_idx = st.selectbox(
                "Pilih pasangan untuk diperiksa",
                options=range(len(pairs)),
                format_func=lambda i: (
                    f"{pairs[i]['skor_kode']:.2f}% | {pairs[i]['nama_a']} ({pairs[i]['nim_a']}) "
                    f"vs {pairs[i]['nama_b']} ({pairs[i]['nim_b']}) [{pairs[i]['status_ambang']}]"
                ),
                key=f"pair_pick_{p_key}",
            )
            pair = pairs[pair_idx]
            pk = pair["pair_key"]

            # Form penandaan manual oleh asprak (FR-70).
            label_options = ["Belum ditinjau", "Wajar", "Perlu ditindaklanjuti", "Terbukti"]
            curr_label = pair.get("label", "Belum ditinjau")
            if curr_label not in label_options:
                curr_label = "Belum ditinjau"

            lc1, lc2, lc3 = st.columns([1.5, 2.5, 1])
            new_label = lc1.selectbox(
                "Penandaan pasangan",
                options=label_options,
                index=label_options.index(curr_label),
                key=f"lbl_{p_key}_{pk}",
            )
            new_note = lc2.text_input(
                "Catatan tinjauan",
                value=str(pair.get("catatan", "")),
                key=f"note_{p_key}_{pk}",
            )
            with lc3:
                st.write("")
                st.write("")
                if st.button("Simpan Penandaan", key=f"save_lbl_{p_key}_{pk}"):
                    p_labels[pk] = {"label": new_label, "catatan": new_note.strip()}
                    pair["label"] = new_label
                    pair["catatan"] = new_note.strip()
                    st.success("Penandaan tersimpan dan tersinkron ke halaman Penilaian.")
                    st.rerun()

            st.divider()
            sub_a = active_subs.get(pair["nim_a"]) or {}
            sub_b = active_subs.get(pair["nim_b"]) or {}
            code_a = [f for f in (sub_a.get("files") or []) if f.get("kind") == "code"]
            code_b = [f for f in (sub_b.get("files") or []) if f.get("kind") == "code"]
            ml_a = pair.get("matched_lines_a") or {}
            ml_b = pair.get("matched_lines_b") or {}

            left_col, right_col = st.columns(2)
            with left_col:
                st.markdown(f"**{pair['nama_a']} (`{pair['nim_a']}`)**")
                if not code_a:
                    st.info("Tidak ada berkas kode.")
                else:
                    fa_idx = st.selectbox(
                        "Berkas A",
                        options=range(len(code_a)),
                        format_func=lambda i: code_a[i].get("rel_path", ""),
                        key=f"fa_{p_key}_{pk}",
                    )
                    fa = code_a[fa_idx]
                    p_a = Path(str(fa.get("abs_path", "")))
                    if p_a.exists():
                        src_a = read_text_file_safe(p_a)
                        hit_a = set(ml_a.get(fa.get("rel_path", ""), []))
                        st.markdown(_render_highlighted_code(src_a, hit_a), unsafe_allow_html=True)
                    else:
                        st.error("Berkas sementara tidak ditemukan. Unggah ulang ZIP di halaman Submission.")

            with right_col:
                st.markdown(f"**{pair['nama_b']} (`{pair['nim_b']}`)**")
                if not code_b:
                    st.info("Tidak ada berkas kode.")
                else:
                    fb_idx = st.selectbox(
                        "Berkas B",
                        options=range(len(code_b)),
                        format_func=lambda i: code_b[i].get("rel_path", ""),
                        key=f"fb_{p_key}_{pk}",
                    )
                    fb = code_b[fb_idx]
                    p_b = Path(str(fb.get("abs_path", "")))
                    if p_b.exists():
                        src_b = read_text_file_safe(p_b)
                        hit_b = set(ml_b.get(fb.get("rel_path", ""), []))
                        st.markdown(_render_highlighted_code(src_b, hit_b), unsafe_allow_html=True)
                    else:
                        st.error("Berkas sementara tidak ditemukan. Unggah ulang ZIP di halaman Submission.")

    with tab_export:
        kelas = st.session_state.get("kelas") or "Kelas"
        c_xlsx, c_html = st.columns(2)
        c_xlsx.download_button(
            "Unduh Laporan Kemiripan (.xlsx)",
            data=export_similarity_excel(pairs, selected_p),
            file_name=f"laporan_kemiripan_p{selected_p}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
        c_html.download_button(
            "Unduh Laporan Kemiripan (.html)",
            data=export_similarity_html(pairs, selected_p, kelas),
            file_name=f"laporan_kemiripan_p{selected_p}.html",
            mime="text/html",
            width="stretch",
        )

        st.divider()
        st.subheader("Hasil Perbandingan Arsip Semester Lalu (FR-73)")
        if not archive_pairs:
            st.info("Tidak ada kecocokan arsip di atas ambang (atau belum ada ZIP arsip yang diunggah).")
        else:
            st.dataframe(pd.DataFrame(archive_pairs), hide_index=True, width="stretch")


render_similarity_page()
