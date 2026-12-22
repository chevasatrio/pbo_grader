"""Uji integrasi UI AppTest untuk seluruh halaman (1..5) setelah login (T8)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_all_pages_load_cleanly_after_login() -> None:
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.secrets["APP_PASSWORD"] = "tes-rahasia"
    at.run()
    assert not at.exception
    assert at.title[0].value == "PBO Grader"

    at.text_input[0].set_value("tes-rahasia")
    at.button[0].click().run()
    assert not at.exception
    assert at.title[0].value == "Beranda"

    for page_path, expected_title in [
        ("pages/1_Setup.py", "Setup"),
        ("pages/2_Submission.py", "Submission"),
        ("pages/3_Penilaian.py", "Penilaian"),
        ("pages/4_Kemiripan.py", "Kemiripan"),
        ("pages/5_Rekap_Ekspor.py", "Rekap & Ekspor"),
    ]:
        at.switch_page(page_path).run()
        assert not at.exception, f"Exception pada {page_path}: {at.exception}"
        assert at.title[0].value == expected_title

    # FR-72: Penafian wajib selalu tampil di halaman Kemiripan
    at.switch_page("pages/4_Kemiripan.py").run()
    assert any("indikasi awal" in w.value for w in at.warning)
