"""Titik masuk PBO Grader dengan gerbang password (FR-01, FR-02, AC-08)."""

from __future__ import annotations

import streamlit as st

from core.auth import read_configured_password, verify_password
from core.state import (
    count_graded,
    ensure_temp_dir,
    init_session_state,
    logout_session,
)


def _get_app_password() -> str | None:
    try:
        secrets_obj = st.secrets
    except Exception:
        return None
    return read_configured_password(secrets_obj)


def render_login_gate() -> None:
    """Tampilkan halaman gerbang password. Tidak ada halaman lain yang bisa diakses."""
    st.title("PBO Grader")
    st.caption("Draft tanpa arahan desain (T0: kerangka dan gerbang password).")

    configured_password = _get_app_password()
    if configured_password is None:
        st.error(
            "Konfigurasi password belum ditemukan. "
            "Buat file `.streamlit/secrets.toml` berisi `APP_PASSWORD = \"...\"` "
            "untuk menjalankan secara lokal, atau atur `APP_PASSWORD` di menu "
            "Settings > Secrets pada Streamlit Community Cloud."
        )
        return

    with st.form("login_form", clear_on_submit=True):
        password_input = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Masuk")

    if submitted:
        if verify_password(password_input, configured_password):
            st.session_state["authenticated"] = True
            ensure_temp_dir(st.session_state)
            st.rerun()
        else:
            st.error("Password salah. Periksa kembali dan coba lagi.")


def render_sidebar() -> None:
    """Sidebar ringkas sesuai SRS bagian 7."""
    with st.sidebar:
        st.subheader("PBO Grader")
        st.caption("Draft tanpa arahan desain")
        st.divider()

        kelas = st.session_state.get("kelas") or "Belum dimuat"
        roster = st.session_state.get("roster") or []
        praktikum_aktif = st.session_state.get("praktikum_aktif")
        praktikum_label = f"Praktikum {praktikum_aktif}" if praktikum_aktif else "Belum dipilih"
        sudah_dinilai = count_graded(st.session_state)

        st.text(f"Kelas: {kelas}")
        st.text(f"Mahasiswa: {len(roster)}")
        st.text(f"Praktikum aktif: {praktikum_label}")
        st.text(f"Sudah dinilai: {sudah_dinilai}")
        st.divider()

        has_session_data = bool(
            roster
            or st.session_state.get("submissions")
            or st.session_state.get("scores")
        )
        if st.session_state.get("confirm_logout", False):
            st.warning(
                "Keluar akan menghapus seluruh sesi dan berkas sementara. "
                "Pastikan sudah mengunduh JSON sesi atau Excel hasil."
            )
            c_yes, c_no = st.columns(2)
            if c_yes.button("Ya, Keluar", type="primary", width="stretch"):
                logout_session(st.session_state)
                st.rerun()
            if c_no.button("Batal", width="stretch"):
                st.session_state["confirm_logout"] = False
                st.rerun()
        else:
            if st.button("Keluar", width="stretch"):
                if has_session_data:
                    st.session_state["confirm_logout"] = True
                    st.rerun()
                logout_session(st.session_state)
                st.rerun()


def render_home() -> None:
    """Halaman awal setelah login."""
    st.title("Beranda")
    st.caption("Draft tanpa arahan desain.")

    roster = st.session_state.get("roster") or []
    praktikum_list = st.session_state.get("praktikum_list") or []
    warnings = st.session_state.get("excel_warnings") or []

    if not roster:
        st.info(
            "Belum ada Excel penilaian yang dimuat. "
            "Buka menu **1. Setup** di sidebar untuk mengunggah berkas `.xlsx`."
        )
    else:
        col1, col2, col3 = st.columns(3)
        col1.metric("Mahasiswa", len(roster))
        col2.metric("Praktikum", len(praktikum_list))
        col3.metric("Peringatan Excel", len(warnings))
        st.success(
            f"Roster kelas **{st.session_state.get('kelas') or '-'}** siap digunakan."
        )

    st.caption(
        "Gunakan menu di sidebar untuk berpindah antara Setup, Submission, Penilaian, Kemiripan, dan Rekap & Ekspor."
    )


def main() -> None:
    st.set_page_config(page_title="PBO Grader", layout="wide")
    init_session_state(st.session_state)

    if not st.session_state.get("authenticated", False):
        render_login_gate()
        return

    ensure_temp_dir(st.session_state)
    render_sidebar()

    # Hanya daftarkan halaman yang benar-benar ada setelah autentikasi berhasil
    # agar tidak ada bypass URL langsung ke halaman lain (AC-08).
    pages = [
        st.Page(render_home, title="Beranda", default=True),
        st.Page("pages/1_Setup.py", title="1. Setup"),
        st.Page("pages/2_Submission.py", title="2. Submission"),
        st.Page("pages/3_Penilaian.py", title="3. Penilaian"),
        st.Page("pages/4_Kemiripan.py", title="4. Kemiripan"),
        st.Page("pages/5_Rekap_Ekspor.py", title="5. Rekap & Ekspor"),
    ]
    nav = st.navigation(pages)
    nav.run()


if __name__ == "__main__":
    main()
