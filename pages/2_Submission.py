"""Halaman 2 Submission: unggah ZIP aman dan pencocokan ke roster (T3, FR-30..FR-38)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from core.ingest import IngestLimits, UnsafeZipError, extract_submissions_zip
from core.matching import (
    STATUS_COCOK,
    STATUS_GANDA,
    STATUS_KONFIRMASI,
    STATUS_TIDAK_COCOK,
    get_missing_students,
    match_submissions_to_roster,
    recompute_duplicate_statuses,
    summarize_match_counts,
)
from core.state import ensure_temp_dir


def _build_roster_options(roster: list[dict]) -> tuple[list[str], dict[str, str]]:
    options = ["(Tidak dicocokkan)"]
    labels = {"(Tidak dicocokkan)": "(Tidak dicocokkan)"}
    for s in roster:
        nim = str(s.get("nim", ""))
        nama = str(s.get("nama", ""))
        if nim:
            options.append(nim)
            labels[nim] = f"{nim} - {nama}"
    return options, labels


def render_submission_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Submission")
    st.caption(
        "Draft tanpa arahan desain. Unggah ZIP praktikum dan periksa pencocokan mahasiswa."
    )

    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []

    if not roster or not praktikum_list:
        st.info(
            "Roster belum dimuat. Buka halaman **1. Setup** dan unggah berkas Excel penilaian terlebih dahulu."
        )
        return

    default_p = st.session_state.get("praktikum_aktif")
    default_idx = praktikum_list.index(default_p) if default_p in praktikum_list else 0
    selected_p = st.selectbox(
        "Pilih praktikum",
        options=praktikum_list,
        index=default_idx,
        format_func=lambda p: f"Praktikum {p}",
        key="sub_praktikum_select",
    )
    st.session_state["praktikum_aktif"] = selected_p
    p_key = str(selected_p)

    with st.expander("Pengaturan batas keamanan ekstraksi ZIP (FR-31)", expanded=False):
        c1, c2, c3, c4 = st.columns(4)
        max_files = c1.number_input("Maks jumlah berkas", min_value=10, max_value=20000, value=2000, step=100)
        max_total_mb = c2.number_input("Maks total ekstrak (MB)", min_value=5, max_value=1000, value=100, step=10)
        max_single_mb = c3.number_input("Maks per berkas (MB)", min_value=1, max_value=200, value=20, step=5)
        max_depth = c4.number_input("Maks kedalaman ZIP", min_value=1, max_value=5, value=3, step=1)
        fuzzy_thresh = st.slider(
            "Ambang kemiripan nama (rapidfuzz)",
            min_value=40,
            max_value=95,
            value=70,
            step=5,
        )

    uploaded_zip = st.file_uploader(
        f"Unggah satu berkas ZIP utama untuk Praktikum {selected_p}",
        type=["zip"],
        help="Berisi satu ZIP atau satu folder per mahasiswa dengan NIM 12 digit di namanya.",
        key=f"zip_uploader_{p_key}",
    )

    submissions_store = st.session_state.setdefault("submissions", {})

    if uploaded_zip is not None:
        zip_bytes = uploaded_zip.getvalue()
        zip_hash = hashlib.sha256(zip_bytes).hexdigest()
        existing = submissions_store.get(p_key) or {}
        if zip_hash != existing.get("zip_hash"):
            limits = IngestLimits(
                max_files=int(max_files),
                max_total_bytes=int(max_total_mb) * 1024 * 1024,
                max_single_file_bytes=int(max_single_mb) * 1024 * 1024,
                max_nested_depth=int(max_depth),
            )
            temp_root = ensure_temp_dir(st.session_state) / f"praktikum_{p_key}"
            with st.spinner("Mengekstrak ZIP secara aman dan mencocokkan ke roster..."):
                try:
                    ingest_res = extract_submissions_zip(zip_bytes, Path(temp_root), limits=limits)
                except UnsafeZipError as exc:
                    st.error(f"Ekstraksi ZIP ditolak: {exc}")
                except Exception:
                    st.error(
                        "Gagal memproses berkas ZIP. Pastikan berkas tidak rusak dan berformat .zip."
                    )
                else:
                    raw_dicts = [s.to_dict() for s in ingest_res.submissions]
                    matched = match_submissions_to_roster(
                        raw_dicts,
                        roster,
                        fuzzy_threshold=float(fuzzy_thresh),
                    )
                    submissions_store[p_key] = {
                        "zip_name": uploaded_zip.name,
                        "zip_hash": zip_hash,
                        "entries": matched,
                        "ignored_files": ingest_res.ignored_files,
                        "nested_zips_extracted": ingest_res.nested_zips_extracted,
                        "total_files_extracted": ingest_res.total_files_extracted,
                        "total_bytes_extracted": ingest_res.total_bytes_extracted,
                        "warnings": ingest_res.warnings,
                    }
                    st.rerun()

    pack = submissions_store.get(p_key)
    if not pack or not pack.get("entries"):
        st.info("Pilih praktikum lalu unggah ZIP.")
        return

    entries: list[dict] = pack["entries"]
    counts = summarize_match_counts(entries, roster)

    st.success(
        f"ZIP **{pack.get('zip_name', '-')}** selesai diproses "
        f"({pack.get('total_files_extracted', 0)} berkas dinilai diekstrak, "
        f"{pack.get('nested_zips_extracted', 0)} ZIP bersarang, "
        f"{pack.get('ignored_files', 0)} berkas sampah/non-dinilai diabaikan)."
    )

    for warn in pack.get("warnings") or []:
        st.warning(warn)

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(STATUS_COCOK, counts[STATUS_COCOK])
    m2.metric(STATUS_KONFIRMASI, counts[STATUS_KONFIRMASI])
    m3.metric(STATUS_TIDAK_COCOK, counts[STATUS_TIDAK_COCOK])
    m4.metric(STATUS_GANDA, counts[STATUS_GANDA])
    m5.metric("Belum mengumpulkan", counts["Belum mengumpulkan"])

    st.page_link("pages/3_Penilaian.py", label="Lanjut ke Penilaian Otomatis (Auto-Grader)")

    tab_match, tab_missing = st.tabs(["Tabel Pencocokan", "Belum Mengumpulkan"])

    with tab_match:
        options, labels = _build_roster_options(roster)

        summary_rows = []
        for e in entries:
            files = e.get("files") or []
            has_rep = any(f.get("kind") == "report" for f in files)
            summary_rows.append(
                {
                    "ID": e.get("submission_id", ""),
                    "Nama Sumber": e.get("source_name", ""),
                    "NIM Terdeteksi": e.get("detected_nim") or "-",
                    "NIM Roster": e.get("matched_nim") or "-",
                    "Status": e.get("status", ""),
                    "Dipakai": "Ya" if e.get("active", True) else "Tidak",
                    "Jml Berkas": len(files),
                    "Ada Laporan": "Ya" if has_rep else "Tidak",
                    "Alasan": e.get("reason", ""),
                }
            )
        st.dataframe(pd.DataFrame(summary_rows), hide_index=True, width="stretch")

        st.divider()
        st.subheader("Perbaiki Pencocokan Manual & Pilih Submission Ganda")
        st.caption(
            "Ubah dropdown bila hasil otomatis perlu dikoreksi. Untuk NIM ganda, tandai satu submission sebagai dipakai."
        )

        # Prioritaskan menampilkan yang butuh tindakan terlebih dahulu.
        priority_order = {
            STATUS_GANDA: 0,
            STATUS_TIDAK_COCOK: 1,
            STATUS_KONFIRMASI: 2,
            STATUS_COCOK: 3,
        }
        sorted_entries = sorted(
            entries,
            key=lambda x: (priority_order.get(x.get("status", ""), 9), x.get("source_name", "")),
        )

        only_issues = st.checkbox(
            "Tampilkan hanya yang perlu konfirmasi / tidak cocok / ganda",
            value=False,
            key=f"only_issues_{p_key}",
        )
        display_entries = (
            [e for e in sorted_entries if e.get("status") != STATUS_COCOK]
            if only_issues
            else sorted_entries
        )

        if not display_entries:
            st.info("Semua submission sudah berstatus Cocok.")
        else:
            changed = False
            for e in display_entries:
                sid = e["submission_id"]
                current_nim = str(e.get("matched_nim") or "(Tidak dicocokkan)")
                if current_nim not in options:
                    current_nim = "(Tidak dicocokkan)"

                c_info, c_sel, c_act = st.columns([3, 3, 1.3])
                with c_info:
                    st.markdown(f"**{e.get('source_name', '')}**")
                    st.caption(f"Status: {e.get('status')} | {e.get('reason', '')}")
                with c_sel:
                    chosen = st.selectbox(
                        f"Mahasiswa untuk {sid}",
                        options=options,
                        index=options.index(current_nim),
                        format_func=lambda k: labels.get(k, k),
                        label_visibility="collapsed",
                        key=f"match_sel_{p_key}_{sid}",
                    )
                with c_act:
                    is_active = st.checkbox(
                        "Dipakai",
                        value=bool(e.get("active", True)),
                        disabled=(e.get("status") != STATUS_GANDA),
                        key=f"match_act_{p_key}_{sid}",
                    )

                new_nim = None if chosen == "(Tidak dicocokkan)" else chosen
                if new_nim != e.get("matched_nim"):
                    e["matched_nim"] = new_nim
                    e["match_method"] = "manual" if new_nim else "none"
                    e["status"] = STATUS_COCOK if new_nim else STATUS_TIDAK_COCOK
                    e["reason"] = (
                        "Ditetapkan manual oleh asprak."
                        if new_nim
                        else "Dikosongkan manual oleh asprak."
                    )
                    e["active"] = True
                    changed = True
                elif e.get("status") == STATUS_GANDA and is_active != bool(e.get("active", True)):
                    # Jadikan submission ini aktif dan nonaktifkan duplikat lain untuk NIM yang sama.
                    for other in entries:
                        if other.get("matched_nim") == e.get("matched_nim"):
                            other["active"] = other["submission_id"] == sid
                    changed = True

            if changed:
                recompute_duplicate_statuses(entries)
                st.rerun()

    with tab_missing:
        missing = get_missing_students(entries, roster)
        if not missing:
            st.success("Semua mahasiswa di roster sudah memiliki submission.")
        else:
            st.caption(f"{len(missing)} mahasiswa belum mengumpulkan pada Praktikum {selected_p}.")
            miss_df = pd.DataFrame(
                [
                    {
                        "No": str(s.get("no", "")),
                        "NIM": str(s.get("nim", "")),
                        "Nama Mahasiswa": str(s.get("nama", "")),
                    }
                    for s in missing
                ]
            )
            st.dataframe(
                miss_df,
                hide_index=True,
                width="stretch",
                column_config={"NIM": st.column_config.TextColumn("NIM")},
            )


render_submission_page()
