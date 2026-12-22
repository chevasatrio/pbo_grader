"""Uji alur UI gerbang password tahap T0 memakai Streamlit AppTest (AC-07, AC-08)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_login_gate_blocks_unauthenticated_access() -> None:
    at = AppTest.from_file(APP_PATH)
    at.secrets["APP_PASSWORD"] = "tes-rahasia"
    at.run()

    assert not at.exception
    assert len(at.title) == 1
    assert at.title[0].value == "PBO Grader"
    assert len(at.text_input) == 1
    assert len(at.sidebar) == 0


def test_login_gate_missing_secret_shows_error() -> None:
    at = AppTest.from_file(APP_PATH)
    at.secrets["APP_PASSWORD"] = ""
    at.run()

    assert not at.exception
    assert len(at.error) == 1
    assert "Konfigurasi password belum ditemukan" in at.error[0].value
    assert len(at.text_input) == 0


def test_login_wrong_password_then_right_password_then_logout() -> None:
    at = AppTest.from_file(APP_PATH)
    at.secrets["APP_PASSWORD"] = "tes-rahasia"
    at.run()

    # Password salah -> tetap di gerbang login dan tampil pesan error.
    at.text_input[0].set_value("salah")
    at.button[0].click().run()
    assert not at.exception
    assert len(at.error) == 1
    assert "Password salah" in at.error[0].value
    assert at.session_state["authenticated"] is False

    # Password benar -> masuk ke Beranda, temp_dir terbuat, sidebar tampil.
    at.text_input[0].set_value("tes-rahasia")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["authenticated"] is True
    assert at.title[0].value == "Beranda"
    sidebar_texts = [t.value for t in at.sidebar.text]
    assert any("Kelas:" in s for s in sidebar_texts)
    assert any("Mahasiswa:" in s for s in sidebar_texts)
    assert any("Praktikum aktif:" in s for s in sidebar_texts)
    assert any("Sudah dinilai:" in s for s in sidebar_texts)
    temp_dir = Path(at.session_state["temp_dir"])
    assert temp_dir.is_dir()

    # Klik Keluar -> sesi kosong, temp_dir terhapus, kembali ke gerbang login.
    keluar_buttons = [b for b in at.sidebar.button if b.label == "Keluar"]
    assert len(keluar_buttons) == 1
    keluar_buttons[0].click().run()
    assert not at.exception
    assert at.session_state["authenticated"] is False
    assert at.session_state["temp_dir"] is None
    assert not temp_dir.exists()
    assert at.title[0].value == "PBO Grader"
