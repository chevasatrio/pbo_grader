"""Model indeks penilaian, validasi, perhitungan skor, dan serialisasi JSON (T2).

Mengikuti spesifikasi FR-20 s.d. FR-27 dan rumus pada SRS bagian 8.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

DEFAULT_PRAKTIKUM_LIST: list[int] = [2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14]
_WEIGHT_TOL = 1e-6


class RubricValidationError(ValueError):
    """Dilempar bila indeks penilaian tidak valid (mis. total bobot bukan 100)."""


def round_score(value: float, digits: int = 2) -> float:
    """Bulatkan skor secara konsisten memakai ROUND_HALF_UP."""
    quant = Decimal("1").scaleb(-digits)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Component:
    nama: str
    bobot: float
    maks: float = 100.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "nama": self.nama,
            "bobot": float(self.bobot),
            "maks": float(self.maks),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Component:
        if not isinstance(data, dict):
            raise RubricValidationError("Format komponen penilaian harus berupa objek.")
        nama = str(data.get("nama", "")).strip()
        try:
            bobot = float(data.get("bobot", 0))
            maks = float(data.get("maks", 100))
        except (TypeError, ValueError) as exc:
            raise RubricValidationError(
                f"Bobot atau nilai maksimum pada komponen '{nama or '?'}' harus angka."
            ) from exc
        return cls(nama=nama, bobot=bobot, maks=maks)


@dataclass
class LatePolicy:
    mode: str = "persen_per_hari"  # "tanpa" | "persen_per_hari"
    persen: float = 10.0
    maks_persen: float = 50.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "persen": float(self.persen),
            "maks_persen": float(self.maks_persen),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> LatePolicy:
        if not isinstance(data, dict):
            return cls(mode="tanpa", persen=0.0, maks_persen=0.0)
        mode = str(data.get("mode", "tanpa")).strip().lower()
        if mode not in ("tanpa", "persen_per_hari"):
            raise RubricValidationError(
                f"Mode aturan keterlambatan '{mode}' tidak dikenal. "
                "Gunakan 'tanpa' atau 'persen_per_hari'."
            )
        try:
            persen = float(data.get("persen", 0.0))
            maks_persen = float(data.get("maks_persen", 0.0))
        except (TypeError, ValueError) as exc:
            raise RubricValidationError("Persen denda keterlambatan harus angka.") from exc
        return cls(mode=mode, persen=clamp(persen, 0.0, 100.0), maks_persen=clamp(maks_persen, 0.0, 100.0))


@dataclass
class Rubric:
    versi: int = 1
    kelas: str = "SS1DS-04-REG-01"
    komponen_default: list[Component] = field(default_factory=list)
    komponen_per_praktikum: dict[str, list[Component]] = field(default_factory=dict)
    bobot_praktikum: dict[str, float] = field(default_factory=dict)
    tanpa_submission: str = "nol"  # "nol" | "kosong"
    terlambat: LatePolicy = field(default_factory=LatePolicy)
    tenggat_per_praktikum: dict[str, str] = field(default_factory=dict)
    batas_huruf: list[tuple[str, float]] = field(default_factory=list)
    kemiripan: dict[str, Any] = field(default_factory=dict)
    kata_kunci_wajib: dict[str, list[str]] = field(default_factory=dict)

    def get_components(self, praktikum: int | str) -> list[Component]:
        """Kembalikan komponen override bila ada, atau komponen default (FR-22)."""
        key = str(praktikum)
        if key in self.komponen_per_praktikum and self.komponen_per_praktikum[key]:
            return self.komponen_per_praktikum[key]
        return self.komponen_default

    def get_weight_total(self, praktikum: int | str | None = None) -> float:
        comps = self.get_components(praktikum) if praktikum is not None else self.komponen_default
        return sum(float(c.bobot) for c in comps)

    def get_letter_grade(self, nilai_akhir: float) -> str:
        """Tentukan nilai huruf dari batas_huruf yang diurutkan menurun (FR-26)."""
        if not self.batas_huruf:
            return "-"
        sorted_bounds = sorted(self.batas_huruf, key=lambda pair: float(pair[1]), reverse=True)
        for huruf, batas in sorted_bounds:
            if nilai_akhir >= float(batas):
                return huruf
        return sorted_bounds[-1][0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "versi": int(self.versi),
            "kelas": self.kelas,
            "komponen_default": [c.to_dict() for c in self.komponen_default],
            "komponen_per_praktikum": {
                str(k): [c.to_dict() for c in v]
                for k, v in self.komponen_per_praktikum.items()
            },
            "bobot_praktikum": {str(k): float(v) for k, v in self.bobot_praktikum.items()},
            "tanpa_submission": self.tanpa_submission,
            "terlambat": self.terlambat.to_dict(),
            "tenggat_per_praktikum": {
                str(k): str(v) for k, v in self.tenggat_per_praktikum.items() if v
            },
            "batas_huruf": [[str(h), float(b)] for h, b in self.batas_huruf],
            "kemiripan": dict(self.kemiripan),
            "kata_kunci_wajib": {
                str(k): [str(word) for word in words]
                for k, words in self.kata_kunci_wajib.items()
            },
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Rubric:
        if not isinstance(data, dict):
            raise RubricValidationError("Konfigurasi indeks harus berupa objek JSON.")

        raw_default = data.get("komponen_default")
        if not isinstance(raw_default, list) or not raw_default:
            raise RubricValidationError("Field 'komponen_default' wajib berupa daftar komponen yang tidak kosong.")
        komponen_default = [Component.from_dict(item) for item in raw_default]

        raw_overrides = data.get("komponen_per_praktikum") or {}
        if not isinstance(raw_overrides, dict):
            raise RubricValidationError("Field 'komponen_per_praktikum' harus berupa objek.")
        komponen_per_praktikum = {
            str(k): [Component.from_dict(item) for item in v]
            for k, v in raw_overrides.items()
            if isinstance(v, list) and len(v) > 0
        }

        raw_weights = data.get("bobot_praktikum") or {}
        if not isinstance(raw_weights, dict):
            raise RubricValidationError("Field 'bobot_praktikum' harus berupa objek.")
        bobot_praktikum: dict[str, float] = {}
        for k, v in raw_weights.items():
            try:
                bobot_praktikum[str(k)] = max(0.0, float(v))
            except (TypeError, ValueError) as exc:
                raise RubricValidationError(
                    f"Bobot praktikum '{k}' harus berupa angka."
                ) from exc

        tanpa_submission = str(data.get("tanpa_submission", "nol")).strip().lower()
        if tanpa_submission not in ("nol", "kosong"):
            raise RubricValidationError(
                f"Nilai 'tanpa_submission' harus 'nol' atau 'kosong', bukan '{tanpa_submission}'."
            )

        terlambat = LatePolicy.from_dict(data.get("terlambat"))

        raw_tenggat = data.get("tenggat_per_praktikum") or {}
        tenggat_per_praktikum = (
            {str(k): str(v).strip() for k, v in raw_tenggat.items() if str(v).strip()}
            if isinstance(raw_tenggat, dict)
            else {}
        )

        raw_bounds = data.get("batas_huruf") or [["A", 80], ["B", 70], ["C", 60], ["D", 50], ["E", 0]]
        if not isinstance(raw_bounds, list) or not raw_bounds:
            raise RubricValidationError("Field 'batas_huruf' harus berupa daftar [huruf, batas].")
        batas_huruf: list[tuple[str, float]] = []
        for entry in raw_bounds:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise RubricValidationError("Setiap entri 'batas_huruf' harus berisi [huruf, batas].")
            huruf = str(entry[0]).strip()
            try:
                batas = float(entry[1])
            except (TypeError, ValueError) as exc:
                raise RubricValidationError(f"Batas huruf '{huruf}' harus berupa angka.") from exc
            if not huruf:
                raise RubricValidationError("Label nilai huruf tidak boleh kosong.")
            batas_huruf.append((huruf, batas))

        kemiripan = dict(data.get("kemiripan") or {})
        raw_keywords = data.get("kata_kunci_wajib") or {}
        kata_kunci_wajib = (
            {
                str(k): [str(w).strip() for w in v if str(w).strip()]
                for k, v in raw_keywords.items()
                if isinstance(v, list)
            }
            if isinstance(raw_keywords, dict)
            else {}
        )

        return cls(
            versi=int(data.get("versi", 1)),
            kelas=str(data.get("kelas", "")).strip() or "SS1DS-04-REG-01",
            komponen_default=komponen_default,
            komponen_per_praktikum=komponen_per_praktikum,
            bobot_praktikum=bobot_praktikum,
            tanpa_submission=tanpa_submission,
            terlambat=terlambat,
            tenggat_per_praktikum=tenggat_per_praktikum,
            batas_huruf=batas_huruf,
            kemiripan=kemiripan,
            kata_kunci_wajib=kata_kunci_wajib,
        )

    @classmethod
    def from_json(cls, raw_json: str | bytes) -> Rubric:
        try:
            text = raw_json.decode("utf-8") if isinstance(raw_json, bytes) else raw_json
            parsed = json.loads(text)
        except Exception as exc:
            raise RubricValidationError(
                "Berkas JSON konfigurasi indeks tidak dapat dibaca. Pastikan format JSON valid."
            ) from exc
        return cls.from_dict(parsed)


def default_rubric(
    kelas: str = "SS1DS-04-REG-01",
    praktikum_list: list[int] | None = None,
) -> Rubric:
    """Bangun preset awal indeks penilaian sesuai contoh SRS bagian 6.2.

    Semua bobot dan batas huruf adalah contoh awal yang wajib ditinjau/disesuaikan asprak.
    """
    p_list = list(praktikum_list) if praktikum_list else list(DEFAULT_PRAKTIKUM_LIST)
    return Rubric(
        versi=1,
        kelas=kelas,
        komponen_default=[
            Component(nama="Pendahuluan dan tujuan", bobot=10.0, maks=100.0),
            Component(nama="Hasil dan tangkapan layar", bobot=35.0, maks=100.0),
            Component(nama="Analisis", bobot=25.0, maks=100.0),
            Component(nama="Kelengkapan dan kerapian laporan", bobot=20.0, maks=100.0),
            Component(nama="Kesimpulan", bobot=10.0, maks=100.0),
        ],
        komponen_per_praktikum={},
        bobot_praktikum={str(p): 1.0 for p in p_list},
        tanpa_submission="nol",
        terlambat=LatePolicy(mode="persen_per_hari", persen=10.0, maks_persen=50.0),
        tenggat_per_praktikum={},
        batas_huruf=[("A", 80.0), ("B", 70.0), ("C", 60.0), ("D", 50.0), ("E", 0.0)],
        kemiripan={
            "k": 5,
            "w": 4,
            "ambang_tinjau": 70,
            "ambang_mirip": 85,
            "normalisasi_identifier": True,
            "abaikan_string": False,
        },
        kata_kunci_wajib={
            "10": ["try", "catch", "Scanner"],
            "14": ["PreparedStatement"],
        },
    )


def sync_rubric_praktikum_weights(rubric: Rubric, praktikum_list: list[int]) -> Rubric:
    """Pastikan setiap praktikum dari Excel memiliki entri bobot (default 1.0)."""
    for p in praktikum_list:
        key = str(p)
        if key not in rubric.bobot_praktikum:
            rubric.bobot_praktikum[key] = 1.0
    return rubric


def validate_components(components: list[Component], label: str = "Umum") -> list[str]:
    """Validasi daftar komponen penilaian. Mengembalikan daftar pesan error (kosong bila valid)."""
    errors: list[str] = []
    if not components:
        return [f"Komponen ({label}): daftar komponen tidak boleh kosong."]

    seen_names: set[str] = set()
    total_bobot = 0.0

    for idx, comp in enumerate(components, start=1):
        name = comp.nama.strip()
        if not name:
            errors.append(f"Komponen ({label}) baris {idx}: nama komponen tidak boleh kosong.")
        elif name.lower() in seen_names:
            errors.append(f"Komponen ({label}): nama komponen ganda '{name}'.")
        else:
            seen_names.add(name.lower())

        if comp.bobot < 0:
            errors.append(f"Komponen ({label}) '{name or idx}': bobot tidak boleh negatif.")
        if comp.maks <= 0:
            errors.append(
                f"Komponen ({label}) '{name or idx}': nilai maksimum harus lebih dari 0."
            )
        total_bobot += float(comp.bobot)

    if abs(total_bobot - 100.0) > _WEIGHT_TOL:
        errors.append(
            f"Komponen ({label}): total bobot harus tepat 100 (saat ini {total_bobot:.2f})."
        )

    return errors


def validate_rubric(rubric: Rubric) -> list[str]:
    """Validasi keseluruhan indeks penilaian (default, override, huruf, keterlambatan)."""
    errors = validate_components(rubric.komponen_default, label="Umum")

    for p_key, comps in rubric.komponen_per_praktikum.items():
        errors.extend(validate_components(comps, label=f"Praktikum {p_key}"))

    if rubric.tanpa_submission not in ("nol", "kosong"):
        errors.append("Pengaturan tanpa submission harus 'nol' atau 'kosong'.")

    if rubric.terlambat.mode not in ("tanpa", "persen_per_hari"):
        errors.append("Mode aturan keterlambatan tidak valid.")
    if rubric.terlambat.persen < 0 or rubric.terlambat.persen > 100:
        errors.append("Persen denda per hari harus di antara 0 dan 100.")
    if rubric.terlambat.maks_persen < 0 or rubric.terlambat.maks_persen > 100:
        errors.append("Batas maksimal denda harus di antara 0 dan 100.")

    if not rubric.batas_huruf:
        errors.append("Batas nilai huruf tidak boleh kosong.")
    else:
        seen_letters: set[str] = set()
        for huruf, batas in rubric.batas_huruf:
            if not huruf.strip():
                errors.append("Label nilai huruf tidak boleh kosong.")
            elif huruf.strip().upper() in seen_letters:
                errors.append(f"Label nilai huruf ganda '{huruf}'.")
            else:
                seen_letters.add(huruf.strip().upper())
            if batas < 0 or batas > 100:
                errors.append(f"Batas huruf '{huruf}' harus di antara 0 dan 100.")

    for p_key, w in rubric.bobot_praktikum.items():
        if w < 0:
            errors.append(f"Bobot Praktikum {p_key} tidak boleh negatif.")

    return errors


def is_rubric_valid(rubric: Rubric, praktikum: int | str | None = None) -> bool:
    if praktikum is not None:
        return len(validate_components(rubric.get_components(praktikum), label=f"Praktikum {praktikum}")) == 0
    return len(validate_rubric(rubric)) == 0


def compute_late_days(submitted_at: datetime | None, deadline: datetime | None) -> int:
    """Hitung jumlah hari keterlambatan (dibulatkan ke atas per 24 jam)."""
    if submitted_at is None or deadline is None:
        return 0
    delta_seconds = (submitted_at - deadline).total_seconds()
    if delta_seconds <= 0:
        return 0
    return math.ceil(delta_seconds / 86400.0)


def compute_late_penalty_fraction(policy: LatePolicy, days_late: int) -> float:
    """Kembalikan fraksi denda keterlambatan (0.0 sampai 1.0)."""
    if policy.mode != "persen_per_hari" or days_late <= 0:
        return 0.0
    raw_percent = min(policy.persen * days_late, policy.maks_persen)
    return clamp(raw_percent / 100.0, 0.0, 1.0)


def compute_praktikum_score(
    components: list[Component],
    nilai_komponen: dict[str, float],
    denda_fraction: float = 0.0,
    penyesuaian_fraction: float = 0.0,
) -> tuple[float, float]:
    """Hitung (skor_praktikum, skor_akhir_praktikum) sesuai SRS bagian 8.

    Mengangkat RubricValidationError bila komponen tidak valid (mis. total bobot != 100).
    """
    errors = validate_components(components, label="Hitung")
    if errors:
        raise RubricValidationError(" ".join(errors))

    raw_score = 0.0
    for comp in components:
        nilai = float(nilai_komponen.get(comp.nama, 0.0))
        nilai = clamp(nilai, 0.0, float(comp.maks))
        raw_score += (nilai / float(comp.maks)) * float(comp.bobot)

    denda_clamped = clamp(float(denda_fraction), 0.0, 1.0)
    penyesuaian_clamped = clamp(float(penyesuaian_fraction), 0.0, 1.0)

    skor_praktikum = clamp(raw_score, 0.0, 100.0)
    skor_akhir = clamp(
        skor_praktikum * (1.0 - denda_clamped) * (1.0 - penyesuaian_clamped),
        0.0,
        100.0,
    )
    return round_score(skor_praktikum), round_score(skor_akhir)


def compute_final_score(
    scores_by_praktikum: dict[str, float | None],
    bobot_praktikum: dict[str, float],
    tanpa_submission: str = "nol",
    praktikum_list: list[int] | None = None,
) -> float | None:
    """Hitung nilai akhir berbobot lintas praktikum (FR-50, FR-55, SRS bagian 8).

    scores_by_praktikum memetakan kunci praktikum (mis. '2', '3', '10') ke:
    - float: skor akhir praktikum (0..100)
    - None: mahasiswa tidak mengumpulkan pada praktikum tersebut
    """
    keys = (
        [str(p) for p in praktikum_list]
        if praktikum_list is not None
        else list(bobot_praktikum.keys()) or list(scores_by_praktikum.keys())
    )

    weighted_sum = 0.0
    weight_sum = 0.0

    for key in keys:
        w = float(bobot_praktikum.get(key, 1.0))
        if w <= 0:
            continue
        score = scores_by_praktikum.get(key)
        if score is None:
            if tanpa_submission == "nol":
                weight_sum += w
            # bila "kosong", keluarkan dari pembagi
            continue
        weighted_sum += float(score) * w
        weight_sum += w

    if weight_sum <= 0:
        return None
    return round_score(clamp(weighted_sum / weight_sum, 0.0, 100.0))
