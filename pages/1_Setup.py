"""Halaman 1 Setup: Excel penilaian, indeks penilaian, dan sesi JSON (T1 & T2)."""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from core.auto_grader import parse_deadline_dt
from core.excel_io import ExcelParseError, ParsedExcel, column_summary, parse_excel_bytes
from core.rubric import (
    Component,
    DEFAULT_PRAKTIKUM_LIST,
    LatePolicy,
    Rubric,
    RubricValidationError,
    compute_late_penalty_fraction,
    compute_praktikum_score,
    default_rubric,
    sync_rubric_praktikum_weights,
    validate_components,
    validate_rubric,
)
from core.state import export_session_json, import_session_json


def _get_or_init_rubric() -> Rubric:
    """Ambil Rubric dari session state (disimpan sebagai dict agar JSON-serializable)."""
    kelas = st.session_state.get("kelas") or "SS1DS-04-REG-01"
    praktikum_list = st.session_state.get("praktikum_list") or DEFAULT_PRAKTIKUM_LIST
    raw = st.session_state.get("rubric")
    if isinstance(raw, dict):
        try:
            rubric = Rubric.from_dict(raw)
        except RubricValidationError:
            rubric = default_rubric(kelas=kelas, praktikum_list=praktikum_list)
    else:
        rubric = default_rubric(kelas=kelas, praktikum_list=praktikum_list)

    sync_rubric_praktikum_weights(rubric, praktikum_list)
    st.session_state["rubric"] = rubric.to_dict()
    return rubric


def _save_rubric(rubric: Rubric) -> None:
    st.session_state["rubric"] = rubric.to_dict()


def _df_to_components(df: pd.DataFrame) -> list[Component]:
    comps: list[Component] = []
    for _, row in df.iterrows():
        nama_raw = row.get("Komponen")
        bobot_raw = row.get("Bobot (%)")
        maks_raw = row.get("Nilai Maks")
        nama = "" if pd.isna(nama_raw) else str(nama_raw).strip()
        # Lewati baris kosong yang baru ditambahkan pengguna.
        if not nama and pd.isna(bobot_raw) and pd.isna(maks_raw):
            continue
        bobot = 0.0 if pd.isna(bobot_raw) else float(bobot_raw)
        maks = 100.0 if pd.isna(maks_raw) else float(maks_raw)
        comps.append(Component(nama=nama, bobot=bobot, maks=maks))
    return comps


def _components_to_df(components: list[Component]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Komponen": c.nama, "Bobot (%)": float(c.bobot), "Nilai Maks": float(c.maks)}
            for c in components
        ]
    )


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

    # Sinkronkan kelas dan bobot praktikum di indeks penilaian bila sudah ada.
    rubric = _get_or_init_rubric()
    rubric.kelas = st.session_state["kelas"]
    sync_rubric_praktikum_weights(rubric, parsed.praktikum_list)
    _save_rubric(rubric)


def _render_excel_tab() -> None:
    uploaded = st.file_uploader(
        "Pilih berkas Excel penilaian (.xlsx)",
        type=["xlsx"],
        help="Sheet 'Nilai Praktikum' dengan kolom judul NIM, Nama Mahasiswa, dan Praktikum N.",
        key="excel_uploader",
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

    meta = st.session_state.get("excel_meta")
    if meta is None:
        st.info("Unggah Excel penilaian untuk memulai.")
        return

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
            st.dataframe(info_df, hide_index=True, width="stretch")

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
        st.dataframe(warn_df, hide_index=True, width="stretch")

    sub_roster, sub_praktikum, sub_initial = st.tabs(
        ["Daftar Mahasiswa", "Kolom Praktikum", "Nilai Awal"]
    )

    with sub_roster:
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
                width="stretch",
                column_config={
                    "NIM": st.column_config.TextColumn("NIM"),
                    "Nama Mahasiswa": st.column_config.TextColumn("Nama Mahasiswa"),
                },
            )

    with sub_praktikum:
        col_rows = meta.get("column_summary") or []
        if not col_rows:
            st.info("Tidak ada kolom praktikum yang terdeteksi.")
        else:
            st.dataframe(
                pd.DataFrame(col_rows),
                hide_index=True,
                width="stretch",
            )

    with sub_initial:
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
            st.caption(f"Terdeteksi nilai awal pada {len(score_rows)} mahasiswa.")
            st.dataframe(
                pd.DataFrame(score_rows),
                hide_index=True,
                width="stretch",
                column_config={"NIM": st.column_config.TextColumn("NIM")},
            )


def _render_rubric_tab() -> None:
    rubric = _get_or_init_rubric()
    praktikum_list = st.session_state.get("praktikum_list") or DEFAULT_PRAKTIKUM_LIST

    st.caption(
        "Angka awal di bawah hanya contoh dari SRS. Sesuaikan dengan indeks penilaian resmi kelasmu."
    )

    # Ringkasan validasi global indeks.
    global_errors = validate_rubric(rubric)
    if global_errors:
        st.error("Indeks penilaian belum valid:\n- " + "\n- ".join(global_errors))
    else:
        st.success("Indeks penilaian valid (seluruh total bobot komponen tepat 100).")

    sub_umum, sub_override, sub_bobot, sub_aturan, sub_uji, sub_json = st.tabs(
        [
            "Komponen Umum",
            "Override Per Praktikum",
            "Bobot Praktikum",
            "Huruf & Denda",
            "Uji Hitung Cepat",
            "Simpan/Muat JSON",
        ]
    )

    with sub_umum:
        st.write("Atur komponen penilaian umum yang berlaku untuk semua praktikum:")
        edited_df = st.data_editor(
            _components_to_df(rubric.komponen_default),
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            column_config={
                "Komponen": st.column_config.TextColumn("Komponen", required=True),
                "Bobot (%)": st.column_config.NumberColumn(
                    "Bobot (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.2f"
                ),
                "Nilai Maks": st.column_config.NumberColumn(
                    "Nilai Maks", min_value=0.01, step=5.0, format="%.2f"
                ),
            },
            key="rubric_default_editor",
        )
        edited_comps = _df_to_components(edited_df)
        total_default = sum(c.bobot for c in edited_comps)
        st.metric("Total bobot (Umum)", f"{total_default:.2f} / 100.00")

        default_errors = validate_components(edited_comps, label="Umum")
        if default_errors:
            st.warning("\n".join(default_errors))

        if st.button("Simpan Komponen Umum", key="save_default_comps"):
            rubric.komponen_default = edited_comps
            _save_rubric(rubric)
            st.rerun()

    with sub_override:
        selected_p = st.selectbox(
            "Pilih praktikum",
            options=praktikum_list,
            format_func=lambda p: f"Praktikum {p}",
            key="override_praktikum_select",
        )
        p_key = str(selected_p)
        has_override = p_key in rubric.komponen_per_praktikum

        if not has_override:
            st.info(
                f"Praktikum {selected_p} sedang memakai **Komponen Umum**."
            )
            if st.button(f"Buat Override untuk Praktikum {selected_p}", key=f"create_ov_{p_key}"):
                rubric.komponen_per_praktikum[p_key] = [
                    Component(nama=c.nama, bobot=c.bobot, maks=c.maks)
                    for c in rubric.komponen_default
                ]
                _save_rubric(rubric)
                st.rerun()
        else:
            st.write(f"Komponen khusus untuk **Praktikum {selected_p}**:")
            ov_df = st.data_editor(
                _components_to_df(rubric.komponen_per_praktikum[p_key]),
                num_rows="dynamic",
                width="stretch",
                hide_index=True,
                column_config={
                    "Komponen": st.column_config.TextColumn("Komponen", required=True),
                    "Bobot (%)": st.column_config.NumberColumn(
                        "Bobot (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.2f"
                    ),
                    "Nilai Maks": st.column_config.NumberColumn(
                        "Nilai Maks", min_value=0.01, step=5.0, format="%.2f"
                    ),
                },
                key=f"rubric_ov_editor_{p_key}",
            )
            ov_comps = _df_to_components(ov_df)
            total_ov = sum(c.bobot for c in ov_comps)
            st.metric(f"Total bobot (Praktikum {selected_p})", f"{total_ov:.2f} / 100.00")

            ov_errors = validate_components(ov_comps, label=f"Praktikum {selected_p}")
            if ov_errors:
                st.warning("\n".join(ov_errors))

            col_save, col_reset = st.columns(2)
            with col_save:
                if st.button(f"Simpan Override Praktikum {selected_p}", key=f"save_ov_{p_key}"):
                    rubric.komponen_per_praktikum[p_key] = ov_comps
                    _save_rubric(rubric)
                    st.rerun()
            with col_reset:
                if st.button("Hapus Override (Kembali ke Umum)", key=f"del_ov_{p_key}"):
                    rubric.komponen_per_praktikum.pop(p_key, None)
                    _save_rubric(rubric)
                    st.rerun()

    with sub_bobot:
        st.write(
            "Atur bobot terhadap nilai akhir (awal: sama rata = 1.00), tenggat opsional, "
            "dan kata kunci kode wajib per praktikum (dipakai oleh Auto-Grader & saran kelengkapan)."
        )
        weight_df = pd.DataFrame(
            [
                {
                    "Praktikum": int(p),
                    "Label": f"Praktikum {p}",
                    "Bobot": float(rubric.bobot_praktikum.get(str(p), 1.0)),
                    "Tenggat (opsional)": rubric.tenggat_per_praktikum.get(str(p), ""),
                    "Kata Kunci Wajib": ", ".join(rubric.kata_kunci_wajib.get(str(p)) or []),
                }
                for p in praktikum_list
            ]
        )
        edited_weights = st.data_editor(
            weight_df,
            width="stretch",
            hide_index=True,
            disabled=["Praktikum", "Label"],
            column_config={
                "Bobot": st.column_config.NumberColumn(
                    "Bobot", min_value=0.0, step=0.5, format="%.2f"
                ),
                "Tenggat (opsional)": st.column_config.TextColumn(
                    "Tenggat (YYYY-MM-DD HH:MM)"
                ),
                "Kata Kunci Wajib": st.column_config.TextColumn(
                    "Kata Kunci Wajib (pisah koma)"
                ),
            },
            key="bobot_praktikum_editor",
        )
        if st.button("Simpan Bobot, Tenggat & Kata Kunci", key="save_praktikum_weights"):
            invalid_deadlines: list[str] = []
            pending_weights: dict[str, float] = {}
            pending_deadlines: dict[str, str] = {}
            pending_keywords: dict[str, list[str]] = {}

            for _, row in edited_weights.iterrows():
                key = str(int(row["Praktikum"]))
                pending_weights[key] = max(0.0, float(row["Bobot"]))

                tenggat_raw = row.get("Tenggat (opsional)")
                tenggat_text = "" if pd.isna(tenggat_raw) else str(tenggat_raw).strip()
                if tenggat_text:
                    if parse_deadline_dt(tenggat_text) is None:
                        invalid_deadlines.append(
                            f"Praktikum {key}: '{tenggat_text}' tidak valid (gunakan YYYY-MM-DD HH:MM)."
                        )
                    else:
                        pending_deadlines[key] = tenggat_text

                kw_raw = row.get("Kata Kunci Wajib")
                kw_text = "" if pd.isna(kw_raw) else str(kw_raw).strip()
                kw_list = [item.strip() for item in kw_text.split(",") if item.strip()]
                if kw_list:
                    pending_keywords[key] = kw_list

            if invalid_deadlines:
                st.error(
                    "Format tenggat belum valid sehingga perubahan belum disimpan:\n- "
                    + "\n- ".join(invalid_deadlines)
                )
            else:
                rubric.bobot_praktikum.update(pending_weights)
                for p in praktikum_list:
                    pk = str(p)
                    if pk in pending_deadlines:
                        rubric.tenggat_per_praktikum[pk] = pending_deadlines[pk]
                    else:
                        rubric.tenggat_per_praktikum.pop(pk, None)
                    if pk in pending_keywords:
                        rubric.kata_kunci_wajib[pk] = pending_keywords[pk]
                    else:
                        rubric.kata_kunci_wajib.pop(pk, None)
                _save_rubric(rubric)
                st.success("Bobot, tenggat, dan kata kunci wajib tersimpan.")
                st.rerun()

    with sub_aturan:
        tanpa_sub = st.radio(
            "Perlakuan mahasiswa tanpa submission (FR-25)",
            options=["nol", "kosong"],
            index=0 if rubric.tanpa_submission == "nol" else 1,
            format_func=lambda v: (
                "Dinilai 0 (tetap masuk pembagi)" if v == "nol" else "Dikosongkan (keluar dari pembagi)"
            ),
            key="tanpa_submission_radio",
        )

        st.divider()
        st.write("**Aturan keterlambatan (FR-24)**")
        late_mode = st.selectbox(
            "Mode denda keterlambatan",
            options=["persen_per_hari", "tanpa"],
            index=0 if rubric.terlambat.mode == "persen_per_hari" else 1,
            format_func=lambda v: "Persen per hari" if v == "persen_per_hari" else "Tanpa denda",
            key="late_mode_select",
        )
        col_p, col_m = st.columns(2)
        with col_p:
            late_pct = st.number_input(
                "Denda per hari (%)",
                min_value=0.0,
                max_value=100.0,
                value=float(rubric.terlambat.persen),
                step=1.0,
                disabled=(late_mode == "tanpa"),
                key="late_pct_input",
            )
        with col_m:
            late_max = st.number_input(
                "Maksimal denda (%)",
                min_value=0.0,
                max_value=100.0,
                value=float(rubric.terlambat.maks_persen),
                step=5.0,
                disabled=(late_mode == "tanpa"),
                key="late_max_input",
            )

        st.divider()
        st.write("**Batas nilai huruf (FR-26)**")
        huruf_df = pd.DataFrame(
            [{"Huruf": h, "Batas Bawah": float(b)} for h, b in rubric.batas_huruf]
        )
        edited_huruf = st.data_editor(
            huruf_df,
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            column_config={
                "Huruf": st.column_config.TextColumn("Huruf", required=True),
                "Batas Bawah": st.column_config.NumberColumn(
                    "Batas Bawah", min_value=0.0, max_value=100.0, step=1.0, format="%.2f"
                ),
            },
            key="batas_huruf_editor",
        )

        if st.button("Simpan Aturan & Batas Huruf", key="save_rules_btn"):
            new_bounds: list[tuple[str, float]] = []
            for _, row in edited_huruf.iterrows():
                h_raw = row.get("Huruf")
                b_raw = row.get("Batas Bawah")
                huruf = "" if pd.isna(h_raw) else str(h_raw).strip()
                if not huruf and pd.isna(b_raw):
                    continue
                batas = 0.0 if pd.isna(b_raw) else float(b_raw)
                new_bounds.append((huruf, batas))

            rubric.tanpa_submission = tanpa_sub
            rubric.terlambat = LatePolicy(
                mode=late_mode,
                persen=float(late_pct),
                maks_persen=float(late_max),
            )
            rubric.batas_huruf = new_bounds
            _save_rubric(rubric)
            st.rerun()

    with sub_uji:
        st.write("Simulasikan perhitungan skor praktikum memakai indeks yang tersimpan.")
        uji_p = st.selectbox(
            "Praktikum",
            options=praktikum_list,
            format_func=lambda p: f"Praktikum {p}",
            key="uji_praktikum_select",
        )
        uji_comps = rubric.get_components(uji_p)
        uji_errors = validate_components(uji_comps, label=f"Praktikum {uji_p}")
        can_compute = len(uji_errors) == 0

        if not can_compute:
            st.error(
                "Perhitungan dinonaktifkan karena bobot komponen belum tepat 100.\n- "
                + "\n- ".join(uji_errors)
            )

        sample_scores: dict[str, float] = {}
        for comp in uji_comps:
            sample_scores[comp.nama] = st.number_input(
                f"{comp.nama} (bobot {comp.bobot:.2f}%, maks {comp.maks:.2f})",
                min_value=0.0,
                max_value=float(comp.maks) if comp.maks > 0 else 100.0,
                value=min(80.0, float(comp.maks) if comp.maks > 0 else 100.0),
                step=1.0,
                key=f"uji_score_{uji_p}_{comp.nama}",
            )

        hari_terlambat = st.number_input(
            "Hari terlambat",
            min_value=0,
            max_value=30,
            value=0,
            step=1,
            key="uji_days_late",
        )

        # AC-02: tombol hitung wajib nonaktif bila total bobot != 100.
        if st.button("Hitung Simulasi Skor", disabled=not can_compute, key="uji_hitung_btn"):
            denda = compute_late_penalty_fraction(rubric.terlambat, int(hari_terlambat))
            skor_p, skor_akhir = compute_praktikum_score(
                uji_comps,
                sample_scores,
                denda_fraction=denda,
            )
            huruf = rubric.get_letter_grade(skor_akhir)
            c1, c2, c3 = st.columns(3)
            c1.metric("Skor praktikum", f"{skor_p:.2f}")
            c2.metric("Skor akhir (setelah denda)", f"{skor_akhir:.2f}")
            c3.metric("Nilai huruf", huruf)

    with sub_json:
        st.download_button(
            label="Unduh Konfigurasi Indeks (JSON)",
            data=rubric.to_json().encode("utf-8"),
            file_name="indeks_penilaian.json",
            mime="application/json",
            key="download_rubric_json",
        )

        uploaded_rubric = st.file_uploader(
            "Muat Konfigurasi Indeks (JSON)",
            type=["json"],
            key="rubric_json_uploader",
        )
        if uploaded_rubric is not None:
            raw_bytes = uploaded_rubric.getvalue()
            r_hash = hashlib.sha256(raw_bytes).hexdigest()
            if r_hash != st.session_state.get("rubric_upload_hash"):
                try:
                    loaded = Rubric.from_json(raw_bytes)
                except RubricValidationError as exc:
                    st.error(str(exc))
                else:
                    sync_rubric_praktikum_weights(loaded, praktikum_list)
                    _save_rubric(loaded)
                    st.session_state["rubric_upload_hash"] = r_hash
                    st.success("Konfigurasi indeks berhasil dimuat.")
                    st.rerun()


def _render_session_tab() -> None:
    st.write(
        "Simpan seluruh sesi kerja (indeks, roster metadata, pencocokan, nilai, "
        "dan penandaan kemiripan) sebagai satu berkas JSON agar aman saat aplikasi restart."
    )
    st.caption(
        "Catatan: berkas Excel dan ZIP mentah tidak disimpan di dalam JSON. "
        "Saat memuat ulang sesi, unggah kembali berkas Excel/ZIP bila perlu melihat berkas "
        "atau mengekspor ulang ke Excel."
    )

    session_json = export_session_json(st.session_state)
    st.download_button(
        label="Unduh Sesi Kerja (JSON)",
        data=session_json.encode("utf-8"),
        file_name="pbo_grader_sesi.json",
        mime="application/json",
        key="download_session_json",
    )

    st.divider()
    uploaded_session = st.file_uploader(
        "Muat Ulang Sesi Kerja (JSON)",
        type=["json"],
        key="session_json_uploader",
    )
    if uploaded_session is not None:
        raw_bytes = uploaded_session.getvalue()
        s_hash = hashlib.sha256(raw_bytes).hexdigest()
        if s_hash != st.session_state.get("session_upload_hash"):
            try:
                import_session_json(st.session_state, raw_bytes)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state["session_upload_hash"] = s_hash
                st.success("Sesi kerja berhasil dimuat ulang.")
                st.rerun()


def render_setup_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Setup")
    st.caption(
        "Draft tanpa arahan desain. Tahap T2: Excel penilaian, indeks penilaian, dan sesi JSON."
    )

    tab_excel, tab_rubric, tab_session = st.tabs(
        ["Excel & Roster", "Indeks Penilaian", "Sesi Kerja (JSON)"]
    )

    with tab_excel:
        _render_excel_tab()
    with tab_rubric:
        _render_rubric_tab()
    with tab_session:
        _render_session_tab()


render_setup_page()
