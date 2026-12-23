"""Uji regresi untuk perbaikan celah SRS (pembagi aktif, konfirmasi hapus/timpa, WCAG)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.export import build_recap_rows
from core.rubric import default_rubric

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_recap_denominator_active_only_vs_all() -> None:
    roster = [{"no": 1, "nim": "900000000001", "nama": "Contoh 1", "row": 9}]
    praktikum_list = [2, 3, 4, 10]
    rubric = default_rubric(praktikum_list=praktikum_list)
    rubric.tanpa_submission = "nol"
    scores = {"900000000001": {"10": {"skor_akhir": 80.0}}}
    sub_map = {"10": {"900000000001"}}

    # Mode default SRS (semua 4 praktikum masuk pembagi): 80 / 4 = 20.00
    all_rows = build_recap_rows(
        roster,
        praktikum_list,
        rubric,
        scores,
        submitted_nims_by_praktikum=sub_map,
        include_ungraded_praktikum=True,
    )
    assert all_rows[0]["Nilai Akhir"] == 20.0

    # Mode praktikum aktif saja (hanya P10 yang punya submission/nilai): 80 / 1 = 80.00
    active_rows = build_recap_rows(
        roster,
        praktikum_list,
        rubric,
        scores,
        submitted_nims_by_praktikum=sub_map,
        include_ungraded_praktikum=False,
    )
    assert active_rows[0]["Nilai Akhir"] == 80.0


def test_logout_asks_confirmation_when_session_has_data() -> None:
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.secrets["APP_PASSWORD"] = "tes-rahasia"
    at.run()
    at.text_input[0].set_value("tes-rahasia")
    at.button[0].click().run()
    at.session_state["roster"] = [{"no": 1, "nim": "900000000001", "nama": "Contoh", "row": 9}]
    at.run()

    # Klik Keluar pertama kali -> meminta konfirmasi, belum langsung keluar.
    keluar = [b for b in at.sidebar.button if b.label == "Keluar"]
    assert len(keluar) == 1
    keluar[0].click().run()
    assert at.session_state["authenticated"] is True
    assert any("menghapus seluruh sesi" in w.value for w in at.sidebar.warning)

    # Klik Batal -> tetap login.
    batal = [b for b in at.sidebar.button if b.label == "Batal"]
    assert len(batal) == 1
    batal[0].click().run()
    assert at.session_state["authenticated"] is True

    # Klik Keluar lalu Ya, Keluar -> sesi bersih & kembali ke login.
    keluar = [b for b in at.sidebar.button if b.label == "Keluar"]
    keluar[0].click().run()
    ya = [b for b in at.sidebar.button if b.label == "Ya, Keluar"]
    assert len(ya) == 1
    ya[0].click().run()
    assert at.session_state["authenticated"] is False
    assert at.session_state["roster"] == []
