"""Uji unit untuk indeks penilaian, perhitungan nilai, dan sesi JSON (T2, AC-02, AC-03)."""

from __future__ import annotations

from datetime import datetime

import pytest

from core.rubric import (
    Component,
    LatePolicy,
    Rubric,
    RubricValidationError,
    compute_final_score,
    compute_late_days,
    compute_late_penalty_fraction,
    compute_praktikum_score,
    default_rubric,
    is_rubric_valid,
    validate_components,
    validate_rubric,
)
from core.state import export_session_json, import_session_json, init_session_state


def test_ac03_exact_scoring_example() -> None:
    """SRS bagian 8 / AC-03: 76.50, 68.85, dan 78.45."""
    rubric = default_rubric()
    srs_components = [
        Component(nama="Pendahuluan dan tujuan", bobot=10.0, maks=100.0),
        Component(nama="Implementasi kode", bobot=35.0, maks=100.0),
        Component(nama="Hasil dan tangkapan layar", bobot=20.0, maks=100.0),
        Component(nama="Analisis", bobot=25.0, maks=100.0),
        Component(nama="Kesimpulan", bobot=10.0, maks=100.0),
    ]
    sample_values = {
        "Pendahuluan dan tujuan": 80,
        "Implementasi kode": 90,
        "Hasil dan tangkapan layar": 70,
        "Analisis": 60,
        "Kesimpulan": 80,
    }

    skor_p, skor_tanpa_denda = compute_praktikum_score(
        srs_components,
        sample_values,
        denda_fraction=0.0,
    )
    assert skor_p == 76.50
    assert skor_tanpa_denda == 76.50

    denda_1_hari = compute_late_penalty_fraction(rubric.terlambat, days_late=1)
    assert denda_1_hari == pytest.approx(0.10)

    skor_p2, skor_terlambat = compute_praktikum_score(
        srs_components,
        sample_values,
        denda_fraction=denda_1_hari,
    )
    assert skor_p2 == 76.50
    assert skor_terlambat == 68.85

    nilai_akhir = compute_final_score(
        scores_by_praktikum={"2": 76.50, "3": 68.85, "4": 90.0},
        bobot_praktikum={"2": 1.0, "3": 1.0, "4": 1.0},
        tanpa_submission="nol",
        praktikum_list=[2, 3, 4],
    )
    assert nilai_akhir == 78.45


def test_ac02_invalid_weight_total_blocks_calculation() -> None:
    bad_components = [
        Component(nama="Kode", bobot=50.0, maks=100.0),
        Component(nama="Laporan", bobot=40.0, maks=100.0),
    ]
    errors = validate_components(bad_components, label="Uji")
    assert any("100" in err for err in errors)

    with pytest.raises(RubricValidationError, match="100"):
        compute_praktikum_score(bad_components, {"Kode": 80, "Laporan": 80})

    rubric = default_rubric()
    rubric.komponen_default = bad_components
    assert is_rubric_valid(rubric) is False
    assert is_rubric_valid(rubric, praktikum=2) is False


def test_custom_max_scale_and_similarity_adjustment_clamping() -> None:
    comps = [
        Component(nama="A", bobot=40.0, maks=4.0),
        Component(nama="B", bobot=60.0, maks=20.0),
    ]
    skor_p, skor_akhir = compute_praktikum_score(
        comps,
        {"A": 3.0, "B": 15.0},
        denda_fraction=0.1,
        penyesuaian_fraction=0.2,
    )
    # 3/4*40 + 15/20*60 = 30 + 45 = 75.00; 75 * 0.9 * 0.8 = 54.00
    assert skor_p == 75.00
    assert skor_akhir == 54.00

    # Clamping bila denda > 1.0
    _, clamped = compute_praktikum_score(comps, {"A": 4.0, "B": 20.0}, denda_fraction=1.5)
    assert clamped == 0.00


def test_override_per_praktikum_and_fallback() -> None:
    rubric = default_rubric()
    rubric.komponen_per_praktikum["10"] = [
        Component(nama="Implementasi Exception", bobot=70.0, maks=100.0),
        Component(nama="Analisis", bobot=30.0, maks=100.0),
    ]
    assert len(rubric.get_components(10)) == 2
    assert len(rubric.get_components(2)) == 5
    assert validate_rubric(rubric) == []


def test_final_score_missing_submission_modes_and_weights() -> None:
    # Mode 'nol': praktikum tanpa submission dihitung 0 dan tetap masuk pembagi.
    hasil_nol = compute_final_score(
        scores_by_praktikum={"2": 80.0, "3": None},
        bobot_praktikum={"2": 1.0, "3": 1.0},
        tanpa_submission="nol",
        praktikum_list=[2, 3],
    )
    assert hasil_nol == 40.00

    # Mode 'kosong': praktikum tanpa submission dikeluarkan dari pembagi.
    hasil_kosong = compute_final_score(
        scores_by_praktikum={"2": 80.0, "3": None},
        bobot_praktikum={"2": 1.0, "3": 1.0},
        tanpa_submission="kosong",
        praktikum_list=[2, 3],
    )
    assert hasil_kosong == 80.00

    # Bobot praktikum berbeda.
    hasil_bobot = compute_final_score(
        scores_by_praktikum={"2": 60.0, "3": 90.0},
        bobot_praktikum={"2": 1.0, "3": 2.0},
        tanpa_submission="nol",
        praktikum_list=[2, 3],
    )
    assert hasil_bobot == 80.00


def test_late_days_and_penalty_cap() -> None:
    deadline = datetime(2026, 10, 1, 23, 59)
    on_time = datetime(2026, 10, 1, 20, 0)
    late_2h = datetime(2026, 10, 2, 1, 59)
    late_10d = datetime(2026, 10, 11, 23, 59)

    assert compute_late_days(on_time, deadline) == 0
    assert compute_late_days(late_2h, deadline) == 1
    assert compute_late_days(late_10d, deadline) == 10

    policy = LatePolicy(mode="persen_per_hari", persen=10.0, maks_persen=50.0)
    assert compute_late_penalty_fraction(policy, 10) == pytest.approx(0.50)

    no_penalty = LatePolicy(mode="tanpa", persen=10.0, maks_persen=50.0)
    assert compute_late_penalty_fraction(no_penalty, 10) == 0.0


def test_letter_grade_boundaries() -> None:
    rubric = default_rubric()
    # Sengaja acak urutan untuk memastikan tetap diurutkan menurun.
    rubric.batas_huruf = [("E", 0.0), ("C", 60.0), ("A", 80.0), ("D", 50.0), ("B", 70.0)]

    assert rubric.get_letter_grade(100.0) == "A"
    assert rubric.get_letter_grade(80.0) == "A"
    assert rubric.get_letter_grade(79.99) == "B"
    assert rubric.get_letter_grade(70.0) == "B"
    assert rubric.get_letter_grade(60.0) == "C"
    assert rubric.get_letter_grade(50.0) == "D"
    assert rubric.get_letter_grade(49.99) == "E"
    assert rubric.get_letter_grade(0.0) == "E"


def test_rubric_json_roundtrip_and_invalid_json() -> None:
    original = default_rubric(kelas="CONTOH-01", praktikum_list=[2, 3, 10])
    original.komponen_per_praktikum["10"] = [
        Component(nama="Kode", bobot=80.0, maks=100.0),
        Component(nama="Laporan", bobot=20.0, maks=100.0),
    ]
    original.tenggat_per_praktikum["10"] = "2026-11-01 23:59"

    serialized = original.to_json()
    restored = Rubric.from_json(serialized)
    assert restored.to_dict() == original.to_dict()

    with pytest.raises(RubricValidationError):
        Rubric.from_json("{bukan json")

    with pytest.raises(RubricValidationError, match="komponen_default"):
        Rubric.from_json('{"versi": 1}')


def test_session_json_roundtrip_and_excel_meta_int_keys() -> None:
    state: dict = {}
    init_session_state(state)
    state["kelas"] = "CONTOH-01"
    state["excel_filename"] = "contoh.xlsx"
    state["excel_bytes"] = b"raw-bytes-tidak-disimpan"
    state["excel_meta"] = {
        "sheet_name": "Nilai Praktikum",
        "praktikum_cols": {2: 4, 10: 11},
        "praktikum_titles": {2: "Intro", 10: "Exception"},
    }
    state["roster"] = [{"no": 1, "nim": "900000000001", "nama": "Contoh 1", "row": 9}]
    state["praktikum_list"] = [2, 10]
    state["rubric"] = default_rubric(kelas="CONTOH-01", praktikum_list=[2, 10]).to_dict()
    state["scores"] = {"900000000001": {"2": {"skor_akhir": 76.5}}}

    raw_json = export_session_json(state)
    assert "raw-bytes-tidak-disimpan" not in raw_json

    restored_state: dict = {}
    init_session_state(restored_state)
    import_session_json(restored_state, raw_json)

    assert restored_state["kelas"] == "CONTOH-01"
    assert restored_state["excel_bytes"] is None
    assert restored_state["excel_meta"]["praktikum_cols"] == {2: 4, 10: 11}
    assert restored_state["scores"]["900000000001"]["2"]["skor_akhir"] == 76.5

    with pytest.raises(ValueError, match="versi_sesi"):
        import_session_json(restored_state, '{"halo": "dunia"}')
