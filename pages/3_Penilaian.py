"""Halaman 3 Penilaian: pemeriksaan submission, form nilai, dan tabel cepat (T4 & T7)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core.auto_grader import (
    AutoGradeConfig,
    ComponentScoreRule,
    auto_grade_batch,
    auto_grade_single,
    parse_deadline_dt,
)
from core.checks import (
    check_submission_completeness,
    compile_java_syntax_only,
    is_javac_available,
)
from core.matching import get_active_submissions_by_nim
from core.report_text import extract_report_text, read_text_file_safe
from core.rubric import (
    DEFAULT_PRAKTIKUM_LIST,
    Rubric,
    RubricValidationError,
    compute_late_days,
    compute_praktikum_score,
    default_rubric,
    compute_late_penalty_fraction,
    round_score,
    validate_components,
)

_EXT_TO_LANG = {
    ".java": "java",
    ".jsp": "html",
    ".html": "html",
    ".sql": "sql",
    ".md": "markdown",
}


def _get_rubric() -> Rubric:
    kelas = st.session_state.get("kelas") or "SS1DS-04-REG-01"
    praktikum_list = st.session_state.get("praktikum_list") or DEFAULT_PRAKTIKUM_LIST
    raw = st.session_state.get("rubric")
    if isinstance(raw, dict):
        try:
            return Rubric.from_dict(raw)
        except RubricValidationError:
            pass
    rubric = default_rubric(kelas=kelas, praktikum_list=praktikum_list)
    st.session_state["rubric"] = rubric.to_dict()
    return rubric


def _flagged_nims_for_praktikum(p_key: str) -> set[str]:
    flagged: set[str] = set()
    labels_map = (st.session_state.get("similarity_labels") or {}).get(p_key) or {}
    sim_res = (st.session_state.get("similarity_results") or {}).get(p_key) or {}
    pairs = sim_res.get("pairs") or []

    for pair in pairs:
        pk = pair.get("pair_key", "")
        lbl = (labels_map.get(pk) or {}).get("label") or pair.get("label", "")
        status_ambang = pair.get("status_ambang", "")
        if lbl in ("Perlu ditindaklanjuti", "Terbukti") or (
            lbl == "Belum ditinjau" and status_ambang in ("Perlu ditinjau", "Sangat mirip")
        ):
            flagged.add(str(pair["nim_a"]))
            flagged.add(str(pair["nim_b"]))
    return flagged


def _student_status(
    nim: str,
    p_key: str,
    active_subs: dict[str, dict[str, Any]],
    scores_store: dict[str, dict[str, Any]],
    flagged_nims: set[str],
) -> str:
    if nim in flagged_nims:
        return "Perlu ditinjau"
    per_nim = scores_store.get(nim) or {}
    if p_key in per_nim:
        return "Sudah dinilai"
    if nim not in active_subs:
        return "Tidak mengumpulkan"
    return "Belum dinilai"


def _render_batch_tab(
    roster: list[dict[str, Any]],
    p_key: str,
    selected_p: int,
    active_subs: dict[str, dict[str, Any]],
    rubric: Rubric,
    scores_store: dict[str, dict[str, Any]],
    flagged_nims: set[str],
) -> None:
    """Tabel penilaian cepat menggunakan st.data_editor (FR-45)."""
    comps = rubric.get_components(selected_p)
    comp_errors = validate_components(comps, label=f"Praktikum {selected_p}")
    can_compute = len(comp_errors) == 0

    if not can_compute:
        st.error(
            "Perhitungan skor dinonaktifkan karena total bobot komponen bukan 100.\n- "
            + "\n- ".join(comp_errors)
        )

    rows = []
    init_scores = st.session_state.get("initial_scores") or {}
    for s in roster:
        nim = str(s.get("nim", ""))
        nama = str(s.get("nama", ""))
        rec = (scores_store.get(nim) or {}).get(p_key)
        nilai_komp = rec.get("nilai_komponen", {}) if isinstance(rec, dict) else {}
        hari_telat = int(rec.get("hari_terlambat", 0)) if isinstance(rec, dict) else 0
        penyesuaian_pct = float(rec.get("penyesuaian_persen", 0.0)) if isinstance(rec, dict) else 0.0
        catatan = str(rec.get("catatan", "")) if isinstance(rec, dict) else ""
        status = _student_status(nim, p_key, active_subs, scores_store, flagged_nims)
        init_val = (init_scores.get(nim) or {}).get(p_key)

        row: dict[str, Any] = {
            "NIM": nim,
            "Nama Mahasiswa": nama,
            "Status": status,
        }
        for c in comps:
            default_v = nilai_komp.get(c.nama)
            row[c.nama] = float(default_v) if default_v is not None else (float(init_val) if init_val is not None else 0.0)
        row["Hari Telat"] = hari_telat
        row["Penyesuaian (%)"] = penyesuaian_pct
        row["Catatan"] = catatan
        rows.append(row)

    df = pd.DataFrame(rows)
    col_cfg: dict[str, Any] = {
        "NIM": st.column_config.TextColumn("NIM", disabled=True),
        "Nama Mahasiswa": st.column_config.TextColumn("Nama Mahasiswa", disabled=True),
        "Status": st.column_config.TextColumn("Status", disabled=True),
        "Hari Telat": st.column_config.NumberColumn("Hari Telat", min_value=0, max_value=30, step=1),
        "Penyesuaian (%)": st.column_config.NumberColumn(
            "Penyesuaian (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.1f"
        ),
    }
    for c in comps:
        col_cfg[c.nama] = st.column_config.NumberColumn(
            f"{c.nama} ({c.bobot:.0f}%)",
            min_value=0.0,
            max_value=float(c.maks),
            step=1.0,
            format="%.2f",
        )

    edited_df = st.data_editor(
        df,
        hide_index=True,
        width="stretch",
        disabled=["NIM", "Nama Mahasiswa", "Status"],
        column_config=col_cfg,
        key=f"batch_editor_{p_key}",
    )

    if st.button(
        "Simpan Semua Nilai Tabel Cepat",
        disabled=not can_compute,
        key=f"save_batch_{p_key}",
    ):
        for _, r in edited_df.iterrows():
            nim = str(r["NIM"])
            nilai_map = {c.nama: float(r[c.nama]) for c in comps}
            days_late = int(r["Hari Telat"])
            adj_pct = float(r["Penyesuaian (%)"])
            denda = compute_late_penalty_fraction(rubric.terlambat, days_late)
            skor_p, skor_akhir = compute_praktikum_score(
                comps,
                nilai_map,
                denda_fraction=denda,
                penyesuaian_fraction=adj_pct / 100.0,
            )
            scores_store.setdefault(nim, {})[p_key] = {
                "nilai_komponen": nilai_map,
                "hari_terlambat": days_late,
                "denda_persen": round_score(denda * 100.0),
                "penyesuaian_persen": round_score(adj_pct),
                "skor_praktikum": skor_p,
                "skor_akhir": skor_akhir,
                "catatan": "" if pd.isna(r["Catatan"]) else str(r["Catatan"]).strip(),
                "sumber": "manual",
            }
        st.success(f"Nilai tabel cepat Praktikum {selected_p} berhasil disimpan.")
        st.rerun()


def _render_auto_grader_tab(
    roster: list[dict[str, Any]],
    p_key: str,
    selected_p: int,
    active_subs: dict[str, dict[str, Any]],
    rubric: Rubric,
    scores_store: dict[str, dict[str, Any]],
    flagged_nims: set[str],
) -> None:
    """Tab utama untuk penilaian otomatis laporan praktikum berbasis total skor tiap kriteria."""
    comps = rubric.get_components(selected_p)
    comp_errors = validate_components(comps, label=f"Praktikum {selected_p}")
    can_compute = len(comp_errors) == 0

    st.info(
        "Auto-grader menilai **laporan praktikum** secara otomatis berdasarkan tabel skor tiap kriteria "
        "di bawah ini (deteksi bagian laporan, jumlah gambar/screenshot kode & output, dan kecukupan teks). "
        "**Berkas kode terpisah tidak wajib** karena kode sudah ada di tangkapan layar laporan. "
        "Kode mahasiswa tidak pernah dijalankan, dan kemiripan tidak mengurangi nilai otomatis."
    )

    if not active_subs:
        st.warning(
            f"Belum ada submission yang cocok untuk Praktikum {selected_p}. "
            "Unggah ZIP submission terlebih dahulu di halaman **2. Submission**."
        )

    if not can_compute:
        st.error(
            "Penilaian otomatis dinonaktifkan karena total bobot komponen bukan 100.\n- "
            + "\n- ".join(comp_errors)
        )

    # Muat aturan skor tersimpan per praktikum (atau isi default sesuai maks komponen).
    saved_rules_raw: dict[str, dict[str, float]] = st.session_state.get(f"ag_rules_{p_key}") or {}
    rule_rows = []
    for c in comps:
        maks = float(c.maks)
        prev = saved_rules_raw.get(c.nama) or {}
        rule_rows.append(
            {
                "Kriteria": c.nama,
                "Bobot (%)": float(c.bobot),
                "Maks": maks,
                "Skor Penuh": min(maks, float(prev.get("skor_penuh", maks))),
                "Skor Sebagian": min(maks, float(prev.get("skor_sebagian", round(maks * 0.65, 2)))),
                "Skor PDF Scan": min(maks, float(prev.get("skor_scan", round(maks * 0.75, 2)))),
                "Skor Kosong": min(maks, float(prev.get("skor_kosong", 0.0))),
            }
        )

    st.subheader("Atur Skor Tiap Kriteria")
    st.caption(
        "Ubah angka langsung di tabel: **Skor Penuh** (bagian/syarat terpenuhi), "
        "**Skor Sebagian** (laporan ada tapi kurang lengkap), **Skor PDF Scan** (laporan berupa gambar tanpa teks terbaca), "
        "dan **Skor Kosong** (tidak ada laporan)."
    )
    edited_rules_df = st.data_editor(
        pd.DataFrame(rule_rows),
        hide_index=True,
        width="stretch",
        disabled=["Kriteria", "Bobot (%)", "Maks"],
        column_config={
            "Bobot (%)": st.column_config.NumberColumn("Bobot (%)", format="%.2f"),
            "Maks": st.column_config.NumberColumn("Maks", format="%.2f"),
            "Skor Penuh": st.column_config.NumberColumn("Skor Penuh", min_value=0.0, step=5.0, format="%.2f"),
            "Skor Sebagian": st.column_config.NumberColumn("Skor Sebagian", min_value=0.0, step=5.0, format="%.2f"),
            "Skor PDF Scan": st.column_config.NumberColumn("Skor PDF Scan", min_value=0.0, step=5.0, format="%.2f"),
            "Skor Kosong": st.column_config.NumberColumn("Skor Kosong", min_value=0.0, step=5.0, format="%.2f"),
        },
        key=f"ag_rules_editor_{p_key}",
    )

    rules_dict: dict[str, ComponentScoreRule] = {}
    serializable_rules: dict[str, dict[str, float]] = {}
    for _, row in edited_rules_df.iterrows():
        c_name = str(row["Kriteria"])
        maks_val = float(row["Maks"])
        r_obj = ComponentScoreRule(
            skor_penuh=max(0.0, min(maks_val, float(row["Skor Penuh"]))),
            skor_sebagian=max(0.0, min(maks_val, float(row["Skor Sebagian"]))),
            skor_scan=max(0.0, min(maks_val, float(row["Skor PDF Scan"]))),
            skor_kosong=max(0.0, min(maks_val, float(row["Skor Kosong"]))),
        )
        rules_dict[c_name] = r_obj
        serializable_rules[c_name] = {
            "skor_penuh": r_obj.skor_penuh,
            "skor_sebagian": r_obj.skor_sebagian,
            "skor_scan": r_obj.skor_scan,
            "skor_kosong": r_obj.skor_kosong,
        }
    st.session_state[f"ag_rules_{p_key}"] = serializable_rules

    # Pratinjau total skor berbobot untuk tiap kondisi.
    if can_compute:
        def _weighted_preview(attr: str) -> float:
            total = 0.0
            for c in comps:
                maks = float(c.maks) if float(c.maks) > 0 else 100.0
                val = getattr(rules_dict[c.nama], attr)
                total += (val / maks) * float(c.bobot)
            return round(total, 2)

        pm1, pm2, pm3, pm4 = st.columns(4)
        pm1.metric("Total jika Penuh", f"{_weighted_preview('skor_penuh'):.2f}")
        pm2.metric("Total jika Sebagian", f"{_weighted_preview('skor_sebagian'):.2f}")
        pm3.metric("Total jika PDF Scan", f"{_weighted_preview('skor_scan'):.2f}")
        pm4.metric("Total jika Kosong", f"{_weighted_preview('skor_kosong'):.2f}")

    c_img, c_words = st.columns(2)
    target_gambar = c_img.number_input(
        "Minimal gambar / screenshot untuk skor penuh (Hasil)",
        min_value=1,
        max_value=30,
        value=2,
        step=1,
        key=f"ag_gambar_{p_key}",
    )
    target_words = c_words.number_input(
        "Minimal kata laporan untuk skor penuh (Analisis)",
        min_value=20,
        max_value=5000,
        value=150,
        step=25,
        key=f"ag_words_{p_key}",
    )

    default_kw = ", ".join(rubric.kata_kunci_wajib.get(p_key) or [])
    javac_ready = is_javac_available()
    with st.expander("Opsi tambahan (bila praktikum juga mengumpulkan berkas kode)", expanded=False):
        wajib_kode = st.checkbox(
            "Wajib ada berkas kode terpisah (.java / .jsp / .html / .sql)",
            value=False,
            help="Biarkan tidak dicentang bila kode sudah tercantum sebagai screenshot di laporan.",
            key=f"ag_wajib_kode_{p_key}",
        )
        target_loc = st.number_input(
            "Minimal baris kode (LOC) bila ada komponen kode",
            min_value=5,
            max_value=2000,
            value=40,
            step=5,
            key=f"ag_loc_{p_key}",
        )
        kw_input = st.text_input(
            "Kata kunci kode wajib (opsional, pisahkan dengan koma)",
            value=default_kw,
            help="Hanya dicek bila ada berkas kode terpisah atau opsi wajib kode aktif.",
            key=f"ag_kw_{p_key}",
        )
        req_files_input = st.text_input(
            "Nama berkas wajib (opsional, pisahkan dengan koma)",
            value="",
            help="Contoh: laporan.pdf",
            key=f"ag_files_{p_key}",
        )
        use_javac = st.checkbox(
            "Cek kompilasi sintaks Java (javac)"
            + ("" if javac_ready else " — javac tidak tersedia"),
            value=False,
            disabled=not javac_ready,
            key=f"ag_javac_{p_key}",
        )

    o1, o2 = st.columns(2)
    grade_missing = o1.checkbox(
        "Beri skor 0 untuk yang tidak mengumpulkan",
        value=(rubric.tanpa_submission == "nol"),
        key=f"ag_missing_{p_key}",
    )
    overwrite = o2.checkbox(
        "Timpa nilai yang sudah ada",
        value=False,
        key=f"ag_overwrite_{p_key}",
    )

    existing_count = sum(
        1 for s in roster if isinstance((scores_store.get(str(s.get("nim", ""))) or {}).get(p_key), dict)
    )
    confirm_overwrite = True
    if overwrite and existing_count > 0:
        confirm_overwrite = st.checkbox(
            f"Konfirmasi: saya yakin ingin menimpa {existing_count} nilai yang sudah tersimpan pada Praktikum {selected_p}",
            value=False,
            key=f"ag_confirm_overwrite_{p_key}",
        )

    parsed_kw = [k.strip() for k in kw_input.split(",") if k.strip()]
    parsed_files = [f.strip() for f in req_files_input.split(",") if f.strip()]

    if st.button(
        f"Generate Nilai Otomatis Praktikum {selected_p} ({len(active_subs)} submission)",
        type="primary",
        disabled=(not can_compute or len(active_subs) == 0 or not confirm_overwrite),
        width="stretch",
        key=f"run_ag_{p_key}",
    ):
        # Sinkronkan kata kunci wajib ke rubrik sesi agar ikut tersimpan di JSON indeks/sesi.
        if parsed_kw:
            rubric.kata_kunci_wajib[p_key] = parsed_kw
        else:
            rubric.kata_kunci_wajib.pop(p_key, None)
        st.session_state["rubric"] = rubric.to_dict()

        cfg = AutoGradeConfig(
            target_loc=int(target_loc),
            target_report_words=int(target_words),
            target_gambar=int(target_gambar),
            wajib_berkas_kode=bool(wajib_kode),
            use_javac=bool(use_javac),
            grade_missing_as_zero=bool(grade_missing),
            overwrite_existing=bool(overwrite),
            required_keywords=parsed_kw,
            required_files=parsed_files,
            rules_by_component=rules_dict,
        )
        prog = st.progress(0.0, text="Menilai submission secara otomatis...")
        summary = auto_grade_batch(
            roster=roster,
            active_submissions_by_nim=active_subs,
            rubric=rubric,
            praktikum=selected_p,
            scores_store=scores_store,
            config=cfg,
            progress_callback=lambda frac: prog.progress(min(1.0, frac)),
        )
        prog.empty()
        st.session_state[f"ag_last_summary_{p_key}"] = summary
        st.rerun()

    last_summary = st.session_state.get(f"ag_last_summary_{p_key}")
    if last_summary:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Berhasil dinilai", last_summary["graded_count"])
        m2.metric("Dilewati (tidak kumpul)", last_summary["skipped_missing_count"])
        m3.metric("Dilewati (sudah ada nilai)", last_summary["skipped_existing_count"])
        m4.metric("Perlu cek visual (PDF scan)", len(last_summary["scan_warning_nims"]))
        if last_summary["scan_warning_nims"]:
            st.warning(
                "Terdapat laporan PDF scan/tanpa teks pada NIM: "
                + ", ".join(last_summary["scan_warning_nims"])
                + ". Disarankan meninjau ulang secara visual."
            )

    # Tabel hasil nilai otomatis beserta ringkasan laporan.
    result_rows = []
    for s in roster:
        nim = str(s.get("nim", ""))
        rec = (scores_store.get(nim) or {}).get(p_key)
        if not isinstance(rec, dict):
            continue
        metrik = rec.get("metrik_submission") or {}
        row: dict[str, Any] = {
            "NIM": nim,
            "Nama Mahasiswa": str(s.get("nama", "")),
            "Sumber": rec.get("sumber", "manual"),
            "Status": _student_status(nim, p_key, active_subs, scores_store, flagged_nims),
            "Skor Praktikum": round(float(rec.get("skor_praktikum", 0.0)), 2),
            "Denda (%)": round(float(rec.get("denda_persen", 0.0)), 2),
            "Skor Akhir": round(float(rec.get("skor_akhir", 0.0)), 2),
            "Gambar": metrik.get("report_image_count", "-"),
            "Kata Laporan": metrik.get("report_word_count", "-"),
        }
        result_rows.append(row)

    st.divider()
    st.subheader("Hasil Nilai Tersimpan")
    if not result_rows:
        st.info(
            "Belum ada nilai yang digenerate untuk praktikum ini. "
            "Atur skor tiap kriteria lalu klik **Generate Nilai Otomatis** di atas."
        )
        return

    st.dataframe(
        pd.DataFrame(result_rows),
        hide_index=True,
        width="stretch",
        column_config={"NIM": st.column_config.TextColumn("NIM")},
    )

    # Rincian alasan per mahasiswa agar sepenuhnya transparan.
    with st.expander("Lihat rincian alasan penilaian otomatis per mahasiswa", expanded=False):
        options_nim = [r["NIM"] for r in result_rows]
        name_lookup = {r["NIM"]: r["Nama Mahasiswa"] for r in result_rows}
        inspect_nim = st.selectbox(
            "Pilih mahasiswa",
            options=options_nim,
            format_func=lambda n: f"{n} - {name_lookup[n]}",
            key=f"ag_inspect_{p_key}",
        )
        rec = (scores_store.get(inspect_nim) or {}).get(p_key) or {}
        rincian = rec.get("rincian_otomatis") or {}
        if rincian:
            detail_rows = []
            for comp_name, info in rincian.items():
                detail_rows.append(
                    {
                        "Kriteria": comp_name,
                        "Kategori Skor": info.get("tier", "-"),
                        "Skor": f"{float((rec.get('nilai_komponen') or {}).get(comp_name, 0.0)):.2f}",
                        "Alasan": info.get("alasan", ""),
                    }
                )
            st.dataframe(pd.DataFrame(detail_rows), hide_index=True, width="stretch")
        else:
            st.caption("Catatan: " + (rec.get("catatan") or "-"))


def render_grading_page() -> None:
    if not st.session_state.get("authenticated", False):
        st.error("Silakan masuk terlebih dahulu melalui halaman utama.")
        st.stop()

    st.title("Penilaian")
    st.caption("Draft tanpa arahan desain. Periksa berkas mahasiswa dan simpan nilai per komponen.")

    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []
    if not roster or not praktikum_list:
        st.info("Roster belum dimuat. Unggah Excel penilaian terlebih dahulu di halaman **1. Setup**.")
        return

    default_p = st.session_state.get("praktikum_aktif")
    default_idx = praktikum_list.index(default_p) if default_p in praktikum_list else 0
    selected_p = st.selectbox(
        "Pilih praktikum",
        options=praktikum_list,
        index=default_idx,
        format_func=lambda p: f"Praktikum {p}",
        key="grade_praktikum_select",
    )
    st.session_state["praktikum_aktif"] = selected_p
    p_key = str(selected_p)

    rubric = _get_rubric()
    comps = rubric.get_components(selected_p)
    comp_errors = validate_components(comps, label=f"Praktikum {selected_p}")
    can_compute = len(comp_errors) == 0

    sub_pack = (st.session_state.get("submissions") or {}).get(p_key) or {}
    entries = sub_pack.get("entries") or []
    active_subs = get_active_submissions_by_nim(entries)
    scores_store: dict[str, dict[str, Any]] = st.session_state.setdefault("scores", {})
    flagged_nims = _flagged_nims_for_praktikum(p_key)

    if not entries:
        st.info(
            f"Belum ada submission untuk Praktikum {selected_p}. "
            "Unggah ZIP di halaman **2. Submission**, atau tetap isi nilai lewat mode penilaian cepat di bawah."
        )

    tab_auto, tab_detail, tab_batch = st.tabs(
        ["Penilaian Otomatis", "Tinjau / Edit Per Mahasiswa", "Tabel Penilaian Cepat"]
    )

    with tab_auto:
        _render_auto_grader_tab(
            roster,
            p_key,
            selected_p,
            active_subs,
            rubric,
            scores_store,
            flagged_nims,
        )

    with tab_batch:
        _render_batch_tab(
            roster,
            p_key,
            selected_p,
            active_subs,
            rubric,
            scores_store,
            flagged_nims,
        )

    with tab_detail:
        col_list, col_viewer, col_form = st.columns([1.1, 2.0, 1.5])

        with col_list:
            st.subheader("Mahasiswa")
            status_filter = st.selectbox(
                "Filter status",
                options=["Semua", "Belum dinilai", "Sudah dinilai", "Tidak mengumpulkan", "Perlu ditinjau"],
                key=f"grade_filter_{p_key}",
            )
            filtered_roster = []
            for s in roster:
                nim = str(s.get("nim", ""))
                st_label = _student_status(nim, p_key, active_subs, scores_store, flagged_nims)
                if status_filter == "Semua" or st_label == status_filter:
                    filtered_roster.append((s, st_label))

            if not filtered_roster:
                st.info("Tidak ada mahasiswa pada filter ini.")
                return

            nim_options = [str(s["nim"]) for s, _ in filtered_roster]
            status_map = {str(s["nim"]): st_lbl for s, st_lbl in filtered_roster}
            name_map = {str(s["nim"]): str(s["nama"]) for s, _ in filtered_roster}

            state_key_sel = f"grade_selected_nim_{p_key}"
            if st.session_state.get(state_key_sel) not in nim_options:
                st.session_state[state_key_sel] = nim_options[0]

            selected_nim = st.radio(
                "Pilih mahasiswa",
                options=nim_options,
                index=nim_options.index(st.session_state[state_key_sel]),
                format_func=lambda n: f"{name_map[n]} ({status_map[n]})",
                label_visibility="collapsed",
                key=f"radio_nim_{p_key}",
            )
            st.session_state[state_key_sel] = selected_nim
            st.caption(f"NIM: `{selected_nim}`")

        sub = active_subs.get(selected_nim)
        files = (sub or {}).get("files") or []
        code_files = [f for f in files if f.get("kind") == "code"]
        report_files = [f for f in files if f.get("kind") == "report"]

        with col_viewer:
            st.subheader("Berkas Submission")
            if not sub:
                st.info("Mahasiswa ini belum memiliki submission cocok untuk praktikum ini.")
            else:
                req_keywords = rubric.kata_kunci_wajib.get(p_key) or []
                comp_res = check_submission_completeness(files, required_keywords=req_keywords)
                cm1, cm2, cm3 = st.columns(3)
                cm1.metric("Berkas kode", comp_res.code_file_count)
                cm2.metric("Baris kode (LOC)", comp_res.total_loc)
                cm3.metric("Laporan", "Ada" if comp_res.has_report else "Tidak ada")

                if sub.get("latest_timestamp"):
                    st.caption(f"Waktu berkas terbaru di ZIP: `{sub['latest_timestamp']}`")

                tab_kode, tab_lap = st.tabs(["Kode", "Laporan"])

                with tab_kode:
                    if not code_files:
                        st.info("Tidak ada berkas kode (.java, .jsp, .html, .sql).")
                    else:
                        chosen_code = st.selectbox(
                            "Pilih berkas kode",
                            options=range(len(code_files)),
                            format_func=lambda i: code_files[i].get("rel_path", ""),
                            key=f"code_sel_{p_key}_{selected_nim}",
                        )
                        cf = code_files[chosen_code]
                        cp = Path(str(cf.get("abs_path", "")))
                        if not cp.exists():
                            st.error("Berkas sementara tidak ditemukan. Unggah ulang ZIP di halaman Submission.")
                        else:
                            code_text = read_text_file_safe(cp)
                            lang = _EXT_TO_LANG.get(str(cf.get("ext", "")).lower(), "text")
                            st.code(code_text, language=lang, line_numbers=True)

                        st.divider()
                        if is_javac_available():
                            if st.button("Cek Kompilasi Java (Tanpa Eksekusi)", key=f"javac_{p_key}_{selected_nim}"):
                                with st.spinner("Mengompilasi sintaks Java..."):
                                    c_res = compile_java_syntax_only(code_files)
                                if c_res.success:
                                    st.success(c_res.message)
                                elif c_res.success is False:
                                    st.error(c_res.message)
                                    if c_res.stderr:
                                        st.code(c_res.stderr, language="text")
                                else:
                                    st.info(c_res.message)
                        else:
                            st.caption("Compile-check Java (opsional FR-47) tidak aktif karena `javac` belum terpasang.")

                with tab_lap:
                    if not report_files:
                        st.info("Tidak ada berkas laporan (.pdf, .docx, .md).")
                    else:
                        chosen_rep = st.selectbox(
                            "Pilih berkas laporan",
                            options=range(len(report_files)),
                            format_func=lambda i: report_files[i].get("rel_path", ""),
                            key=f"rep_sel_{p_key}_{selected_nim}",
                        )
                        rf = report_files[chosen_rep]
                        rp = Path(str(rf.get("abs_path", "")))
                        if not rp.exists():
                            st.error("Berkas sementara tidak ditemukan. Unggah ulang ZIP di halaman Submission.")
                        else:
                            with st.spinner("Mengekstrak teks laporan..."):
                                ext_rep = extract_report_text(rp)
                            if ext_rep.warning:
                                st.warning(ext_rep.warning)
                            if not ext_rep.is_empty:
                                st.text_area(
                                    "Teks laporan",
                                    value=ext_rep.text,
                                    height=380,
                                    disabled=True,
                                    key=f"rep_txt_{p_key}_{selected_nim}_{chosen_rep}",
                                )

        with col_form:
            st.subheader("Form Nilai")
            if selected_nim in flagged_nims:
                st.warning(
                    "Status kemiripan: **Perlu ditinjau**. Periksa halaman **4. Kemiripan**. Tidak ada denda otomatis."
                )

            if not can_compute:
                st.error(
                    "Total bobot komponen bukan 100. Perhitungan dinonaktifkan.\n- "
                    + "\n- ".join(comp_errors)
                )

            if sub and can_compute:
                if st.button(
                    "Generate Ulang Nilai Mahasiswa Ini",
                    width="stretch",
                    key=f"ag_one_{p_key}_{selected_nim}",
                ):
                    saved_rules = st.session_state.get(f"ag_rules_{p_key}") or {}
                    rules_one = {
                        c_name: ComponentScoreRule(
                            skor_penuh=float(r.get("skor_penuh", 100.0)),
                            skor_sebagian=float(r.get("skor_sebagian", 65.0)),
                            skor_scan=float(r.get("skor_scan", 75.0)),
                            skor_kosong=float(r.get("skor_kosong", 0.0)),
                        )
                        for c_name, r in saved_rules.items()
                    }
                    cfg_one = AutoGradeConfig(
                        target_loc=int(st.session_state.get(f"ag_loc_{p_key}", 40)),
                        target_report_words=int(st.session_state.get(f"ag_words_{p_key}", 150)),
                        target_gambar=int(st.session_state.get(f"ag_gambar_{p_key}", 2)),
                        wajib_berkas_kode=bool(st.session_state.get(f"ag_wajib_kode_{p_key}", False)),
                        use_javac=bool(st.session_state.get(f"ag_javac_{p_key}", False)),
                        grade_missing_as_zero=False,
                        overwrite_existing=True,
                        required_keywords=[
                            k.strip()
                            for k in str(
                                st.session_state.get(
                                    f"ag_kw_{p_key}",
                                    ",".join(rubric.kata_kunci_wajib.get(p_key) or []),
                                )
                            ).split(",")
                            if k.strip()
                        ],
                        rules_by_component=rules_one,
                    )
                    res_one = auto_grade_single(
                        nim=selected_nim,
                        submission=sub,
                        rubric=rubric,
                        praktikum=selected_p,
                        config=cfg_one,
                        existing_record=(scores_store.get(selected_nim) or {}).get(p_key),
                    )
                    if res_one.record is not None:
                        scores_store.setdefault(selected_nim, {})[p_key] = res_one.record
                        st.success("Nilai otomatis berhasil digenerate untuk mahasiswa ini.")
                        st.rerun()

            existing_rec = (scores_store.get(selected_nim) or {}).get(p_key) or {}
            existing_komp = existing_rec.get("nilai_komponen") or {}
            if existing_rec.get("sumber"):
                st.caption(f"Sumber nilai saat ini: **{existing_rec['sumber']}**")
            init_score_val = ((st.session_state.get("initial_scores") or {}).get(selected_nim) or {}).get(p_key)

            # Saran kelengkapan kata kunci (FR-41)
            req_kw = rubric.kata_kunci_wajib.get(p_key) or []
            if sub and req_kw:
                ck = check_submission_completeness(files, required_keywords=req_kw)
                with st.expander("Saran kelengkapan kata kunci (FR-41)", expanded=False):
                    if ck.found_keywords:
                        st.success("Ditemukan: " + ", ".join(ck.found_keywords))
                    if ck.missing_keywords:
                        st.warning("Belum ditemukan: " + ", ".join(ck.missing_keywords))
                    st.caption("Hasil ini hanya saran, bukan nilai final.")

            # Hitung saran hari keterlambatan dari timestamp ZIP vs tenggat (FR-24).
            default_days_late = int(existing_rec.get("hari_terlambat", 0))
            if "hari_terlambat" not in existing_rec and sub:
                deadline_dt = parse_deadline_dt(rubric.tenggat_per_praktikum.get(p_key))
                submitted_dt = parse_deadline_dt(sub.get("latest_timestamp"))
                default_days_late = compute_late_days(submitted_dt, deadline_dt)

            nilai_input: dict[str, float] = {}
            for c in comps:
                default_val = existing_komp.get(c.nama)
                if default_val is None:
                    default_val = init_score_val if init_score_val is not None else 0.0
                nilai_input[c.nama] = st.number_input(
                    f"{c.nama} ({c.bobot:.0f}%, maks {c.maks:.0f})",
                    min_value=0.0,
                    max_value=float(c.maks),
                    value=min(max(0.0, float(default_val)), float(c.maks)),
                    step=1.0,
                    key=f"score_{p_key}_{selected_nim}_{c.nama}",
                )

            hari_telat = st.number_input(
                "Hari terlambat",
                min_value=0,
                max_value=30,
                value=default_days_late,
                step=1,
                key=f"late_{p_key}_{selected_nim}",
            )
            adj_pct = st.number_input(
                "Penyesuaian kemiripan manual (%)",
                min_value=0.0,
                max_value=100.0,
                value=float(existing_rec.get("penyesuaian_persen", 0.0)),
                step=5.0,
                help="Opsional (FR-71). Tidak pernah diterapkan otomatis.",
                key=f"adj_{p_key}_{selected_nim}",
            )
            catatan = st.text_area(
                "Catatan penilaian",
                value=str(existing_rec.get("catatan", "")),
                height=100,
                key=f"note_{p_key}_{selected_nim}",
            )

            if can_compute:
                denda_frac = compute_late_penalty_fraction(rubric.terlambat, int(hari_telat))
                prev_skor_p, prev_skor_akhir = compute_praktikum_score(
                    comps,
                    nilai_input,
                    denda_fraction=denda_frac,
                    penyesuaian_fraction=float(adj_pct) / 100.0,
                )
                sm1, sm2 = st.columns(2)
                sm1.metric("Skor praktikum", f"{prev_skor_p:.2f}")
                sm2.metric("Skor akhir", f"{prev_skor_akhir:.2f}")

            def _persist_current() -> None:
                denda_f = compute_late_penalty_fraction(rubric.terlambat, int(hari_telat))
                sp, sa = compute_praktikum_score(
                    comps,
                    nilai_input,
                    denda_fraction=denda_f,
                    penyesuaian_fraction=float(adj_pct) / 100.0,
                )
                scores_store.setdefault(selected_nim, {})[p_key] = {
                    "nilai_komponen": nilai_input,
                    "hari_terlambat": int(hari_telat),
                    "denda_persen": round_score(denda_f * 100.0),
                    "penyesuaian_persen": round_score(float(adj_pct)),
                    "skor_praktikum": sp,
                    "skor_akhir": sa,
                    "catatan": catatan.strip(),
                    "sumber": "manual",
                }

            b_save, b_next = st.columns(2)
            if b_save.button("Simpan", disabled=not can_compute, width="stretch", key=f"save_{p_key}_{selected_nim}"):
                _persist_current()
                st.success("Nilai disimpan.")
                st.rerun()

            if b_next.button("Simpan & Berikutnya", disabled=not can_compute, width="stretch", key=f"save_next_{p_key}_{selected_nim}"):
                _persist_current()
                curr_idx = nim_options.index(selected_nim)
                if curr_idx + 1 < len(nim_options):
                    st.session_state[state_key_sel] = nim_options[curr_idx + 1]
                st.rerun()


render_grading_page()
