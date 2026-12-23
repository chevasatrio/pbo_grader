"""Mesin penilaian otomatis (auto-grader) berbasis analisis statis yang aman & transparan.

PENTING:
- Modul ini TIDAK PERNAH menjalankan kode submission mahasiswa.
- Skor yang dihasilkan deterministik dan disertai alasan berbasis bukti nyata
  dari berkas kode dan laporan mahasiswa (LOC, kata kunci wajib, struktur OOP,
  ekstraksi teks & deteksi gambar laporan, serta kompilasi sintaks javac opsional).
- Tidak pernah menerapkan pengurangan nilai otomatis untuk indikasi kemiripan.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from core.checks import (
    CompletenessResult,
    check_submission_completeness,
    compile_java_syntax_only,
    is_javac_available,
)
from core.report_text import extract_report_text, read_text_file_safe
from core.rubric import (
    Component,
    Rubric,
    compute_late_days,
    compute_late_penalty_fraction,
    compute_praktikum_score,
    round_score,
    validate_components,
)

# Pola bagian laporan (bahasa Indonesia & Inggris).
_SECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "pendahuluan": re.compile(
        r"\b(pendahuluan|latar\s+belakang|dasar\s+teori|pengantar|introduction)\b",
        re.IGNORECASE,
    ),
    "tujuan": re.compile(r"\b(tujuan|rumusan\s+masalah|objective|goals?)\b", re.IGNORECASE),
    "hasil": re.compile(
        r"\b(hasil|output|tangkapan\s+layar|screenshot|pengujian|uji\s+coba|testing|gambar\s+\d+)\b",
        re.IGNORECASE,
    ),
    "analisis": re.compile(
        r"\b(analisis|analisa|pembahasan|evaluasi|diskusi|penjelasan|analysis|discussion)\b",
        re.IGNORECASE,
    ),
    "kesimpulan": re.compile(
        r"\b(kesimpulan|simpulan|penutup|saran|conclusion|summary)\b",
        re.IGNORECASE,
    ),
}

_ANALYSIS_TERMS_RE = re.compile(
    r"\b(class|object|method|exception|error|fungsi|program|kode|variabel|"
    r"karena|sehingga|penyebab|solusi|inherit|encapsul|polymorph|interface|"
    r"database|query|preparedstatement|output|input|hasil|try|catch)\b",
    re.IGNORECASE,
)

_OOP_PATTERNS: dict[str, re.Pattern[str]] = {
    "class": re.compile(r"\b(class|interface|enum|record)\s+[A-Za-z_]\w*"),
    "method": re.compile(
        r"\b(public|private|protected|static|final|\s)+[A-Za-z_<>\[\]]+\s+[A-Za-z_]\w*\s*\([^;]*\)\s*\{"
    ),
    "encapsulation": re.compile(r"\b(private|protected)\s+"),
    "inheritance_or_poly": re.compile(r"\b(extends|implements|abstract|@Override)\b"),
    "control_flow": re.compile(r"\b(if|else|for|while|switch)\s*\("),
    "exception_handling": re.compile(r"\b(try|catch|finally|throw|throws)\b"),
}

_COMMENT_LINE_RE = re.compile(r"^\s*(//|/\*|\*|<!--|--)")


@dataclass
class ComponentScoreRule:
    """Aturan skor langsung per komponen (dalam poin 0..maks komponen)."""

    skor_penuh: float = 100.0
    skor_sebagian: float = 65.0
    skor_scan: float = 75.0
    skor_kosong: float = 0.0


@dataclass
class AutoGradeConfig:
    target_loc: int = 40
    target_report_words: int = 150
    target_gambar: int = 2
    wajib_berkas_kode: bool = False
    use_javac: bool = False
    grade_missing_as_zero: bool = False
    overwrite_existing: bool = False
    required_keywords: list[str] = field(default_factory=list)
    required_files: list[str] = field(default_factory=list)
    # Persentase bawaan (0..100 terhadap maks komponen) bila rules_by_component kosong.
    default_skor_penuh: float = 100.0
    default_skor_sebagian: float = 65.0
    default_skor_scan: float = 75.0
    default_skor_kosong: float = 0.0
    rules_by_component: dict[str, ComponentScoreRule] = field(default_factory=dict)

    def get_rule(self, component: Component) -> ComponentScoreRule:
        """Ambil aturan skor untuk komponen (dibatasi aman ke [0, maks])."""
        maks = float(component.maks)
        custom = self.rules_by_component.get(component.nama)
        if custom is not None:
            return ComponentScoreRule(
                skor_penuh=max(0.0, min(maks, float(custom.skor_penuh))),
                skor_sebagian=max(0.0, min(maks, float(custom.skor_sebagian))),
                skor_scan=max(0.0, min(maks, float(custom.skor_scan))),
                skor_kosong=max(0.0, min(maks, float(custom.skor_kosong))),
            )
        return ComponentScoreRule(
            skor_penuh=max(0.0, min(maks, maks * (float(self.default_skor_penuh) / 100.0))),
            skor_sebagian=max(0.0, min(maks, maks * (float(self.default_skor_sebagian) / 100.0))),
            skor_scan=max(0.0, min(maks, maks * (float(self.default_skor_scan) / 100.0))),
            skor_kosong=max(0.0, min(maks, maks * (float(self.default_skor_kosong) / 100.0))),
        )


@dataclass
class SubmissionMetrics:
    has_submission: bool
    code_file_count: int = 0
    java_file_count: int = 0
    report_file_count: int = 0
    total_loc: int = 0
    comment_lines: int = 0
    class_count: int = 0
    method_count: int = 0
    oop_signals: list[str] = field(default_factory=list)
    found_keywords: list[str] = field(default_factory=list)
    missing_keywords: list[str] = field(default_factory=list)
    found_required_files: list[str] = field(default_factory=list)
    missing_required_files: list[str] = field(default_factory=list)
    compile_success: bool | None = None
    compile_message: str = ""
    report_word_count: int = 0
    report_page_count: int = 0
    report_image_count: int = 0
    report_is_scan: bool = False
    detected_sections: list[str] = field(default_factory=list)
    analysis_term_hits: int = 0
    report_warnings: list[str] = field(default_factory=list)
    identifier_tokens: set[str] = field(default_factory=set)
    report_text_lower: str = ""

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "code_file_count": self.code_file_count,
            "report_file_count": self.report_file_count,
            "total_loc": self.total_loc,
            "comment_lines": self.comment_lines,
            "class_count": self.class_count,
            "method_count": self.method_count,
            "oop_signals": list(self.oop_signals),
            "found_keywords": list(self.found_keywords),
            "missing_keywords": list(self.missing_keywords),
            "found_required_files": list(self.found_required_files),
            "missing_required_files": list(self.missing_required_files),
            "compile_success": self.compile_success,
            "compile_message": self.compile_message,
            "report_word_count": self.report_word_count,
            "report_page_count": self.report_page_count,
            "report_image_count": self.report_image_count,
            "report_is_scan": self.report_is_scan,
            "detected_sections": list(self.detected_sections),
        }


@dataclass
class AutoGradeResult:
    nim: str
    skipped: bool
    skip_reason: str = ""
    record: dict[str, Any] | None = None


def parse_deadline_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def classify_component(name: str) -> str:
    """Petakan nama komponen rubrik ke kategori evaluator statis."""
    low = (name or "").strip().lower()
    if any(k in low for k in ("pendahuluan", "tujuan", "latar", "dasar teori", "intro")):
        return "pendahuluan"
    if any(k in low for k in ("implementasi", "kode", "code", "program", "source", "algoritma", "logika", "oop")):
        return "implementasi"
    if any(k in low for k in ("hasil", "tangkapan", "screenshot", "output", "pengujian", "testing", "uji", "gambar", "demo")):
        return "hasil"
    if any(k in low for k in ("analisis", "analisa", "pembahasan", "evaluasi", "diskusi", "penjelasan")):
        return "analisis"
    if any(k in low for k in ("kesimpulan", "simpulan", "saran", "penutup", "ringkasan")):
        return "kesimpulan"
    if any(k in low for k in ("kelengkapan", "format", "struktur", "kerapihan", "kerapian", "dokumentasi", "komentar", "laporan")):
        return "kelengkapan"
    return "umum"


def _count_report_images(path: Path) -> int:
    """Hitung jumlah gambar tertanam di DOCX, PDF, atau referensi gambar MD tanpa eksekusi."""
    ext = path.suffix.lower()
    if ext == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                return sum(
                    1
                    for name in zf.namelist()
                    if name.lower().startswith("word/media/") and not name.endswith("/")
                )
        except Exception:
            return 0
    if ext == ".pdf":
        try:
            reader = PdfReader(str(path))
            if getattr(reader, "is_encrypted", False):
                return 0
            total = 0
            for page in reader.pages:
                try:
                    total += len(page.images)
                except Exception:
                    continue
            return total
        except Exception:
            return 0
    if ext == ".md":
        try:
            text = read_text_file_safe(path)
            return len(re.findall(r"!\[[^\]]*\]\([^)]+\)", text))
        except Exception:
            return 0
    return 0


def analyze_submission_metrics(
    submission: dict[str, Any] | None,
    config: AutoGradeConfig,
) -> SubmissionMetrics:
    """Kumpulkan metrik statis terukur dari seluruh berkas satu submission."""
    if not submission:
        return SubmissionMetrics(has_submission=False)

    files = submission.get("files") or []
    code_files = [f for f in files if f.get("kind") == "code"]
    report_files = [f for f in files if f.get("kind") == "report"]
    java_files = [f for f in code_files if str(f.get("ext", "")).lower() == ".java"]

    comp: CompletenessResult = check_submission_completeness(
        files,
        required_keywords=config.required_keywords,
        required_files=config.required_files,
    )

    comment_lines = 0
    combined_code_parts: list[str] = []
    class_names: set[str] = set()

    for f in code_files:
        ap = f.get("abs_path")
        if ap and Path(str(ap)).exists():
            text = read_text_file_safe(ap)
            combined_code_parts.append(text)
            for line in text.splitlines():
                if _COMMENT_LINE_RE.match(line):
                    comment_lines += 1
            for match in re.finditer(r"\bclass\s+([A-Za-z_]\w*)", text):
                class_names.add(match.group(1).lower())

    combined_code = "\n".join(combined_code_parts)
    class_count = len(_OOP_PATTERNS["class"].findall(combined_code))
    method_count = len(_OOP_PATTERNS["method"].findall(combined_code))

    oop_signals: list[str] = []
    for label, pat in _OOP_PATTERNS.items():
        if pat.search(combined_code):
            oop_signals.append(label)

    compile_success: bool | None = None
    compile_msg = ""
    if config.use_javac and java_files and is_javac_available():
        c_res = compile_java_syntax_only(code_files)
        compile_success = c_res.success
        compile_msg = c_res.message

    # Ekstraksi teks & jumlah gambar dari laporan.
    report_texts: list[str] = []
    report_pages = 0
    report_images = 0
    report_warnings: list[str] = []
    saw_pdf_without_text = False

    for rf in report_files:
        ap = rf.get("abs_path")
        if not ap or not Path(str(ap)).exists():
            continue
        p = Path(str(ap))
        ext_rep = extract_report_text(p)
        if ext_rep.page_count:
            report_pages += ext_rep.page_count
        if ext_rep.warning:
            report_warnings.append(ext_rep.warning)
        if not ext_rep.is_empty:
            report_texts.append(ext_rep.text)
        elif p.suffix.lower() == ".pdf" and (ext_rep.page_count or 0) > 0:
            saw_pdf_without_text = True
        report_images += _count_report_images(p)

    combined_report = "\n\n".join(report_texts).strip()
    report_words = len(re.findall(r"\S+", combined_report))
    report_is_scan = len(report_files) > 0 and report_words == 0 and (saw_pdf_without_text or report_images > 0)

    detected_sections: list[str] = [
        sec_name
        for sec_name, pat in _SECTION_PATTERNS.items()
        if combined_report and pat.search(combined_report)
    ]
    analysis_hits = len(_ANALYSIS_TERMS_RE.findall(combined_report)) if combined_report else 0

    return SubmissionMetrics(
        has_submission=True,
        code_file_count=comp.code_file_count,
        java_file_count=len(java_files),
        report_file_count=comp.report_file_count,
        total_loc=comp.total_loc,
        comment_lines=comment_lines,
        class_count=class_count,
        method_count=method_count,
        oop_signals=oop_signals,
        found_keywords=comp.found_keywords,
        missing_keywords=comp.missing_keywords,
        found_required_files=comp.found_required_files,
        missing_required_files=comp.missing_required_files,
        compile_success=compile_success,
        compile_message=compile_msg,
        report_word_count=report_words,
        report_page_count=report_pages,
        report_image_count=report_images,
        report_is_scan=report_is_scan,
        detected_sections=detected_sections,
        analysis_term_hits=analysis_hits,
        report_warnings=report_warnings,
        identifier_tokens=class_names,
        report_text_lower=combined_report.lower(),
    )


def _eval_tier_implementasi(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.code_file_count == 0:
        if not cfg.wajib_berkas_kode and m.report_file_count > 0:
            if m.report_image_count >= cfg.target_gambar:
                return "penuh", f"Kode ditampilkan di tangkapan layar ({m.report_image_count} gambar pada laporan)."
            return "scan" if m.report_is_scan else "sebagian", (
                f"Tidak ada berkas kode terpisah; ditemukan {m.report_image_count} gambar pada laporan."
            )
        return "kosong", "Tidak ada berkas kode."

    issues: list[str] = []
    if m.total_loc < cfg.target_loc:
        issues.append(f"LOC {m.total_loc} < {cfg.target_loc}")
    if m.missing_keywords:
        issues.append(f"kata kunci kurang: {', '.join(m.missing_keywords)}")
    if m.missing_required_files:
        issues.append(f"berkas kurang: {', '.join(m.missing_required_files)}")
    if m.compile_success is False:
        issues.append("error kompilasi javac")

    if not issues:
        return "penuh", f"{m.code_file_count} berkas kode, {m.total_loc} LOC, syarat terpenuhi."
    return "sebagian", f"{m.code_file_count} berkas kode, {m.total_loc} LOC ({'; '.join(issues)})."


def _eval_tier_pendahuluan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.report_file_count == 0:
        return "kosong", "Tidak ada berkas laporan."
    if m.report_is_scan:
        return "scan", "Laporan berupa PDF scan / gambar tanpa teks terbaca."

    has_intro = "pendahuluan" in m.detected_sections
    has_goal = "tujuan" in m.detected_sections
    if has_intro and has_goal:
        return "penuh", "Bagian pendahuluan dan tujuan ditemukan."
    if has_intro or has_goal:
        found = "pendahuluan" if has_intro else "tujuan"
        return "sebagian", f"Hanya bagian {found} yang terdeteksi."
    return "sebagian", "Bagian pendahuluan/tujuan belum terdeteksi di teks laporan."


def _eval_tier_hasil(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.report_file_count == 0:
        if m.code_file_count > 0:
            return "sebagian", "Ada berkas kode, tetapi laporan/screenshot tidak ditemukan."
        return "kosong", "Tidak ada berkas laporan maupun tangkapan layar."
    if m.report_is_scan:
        if m.report_image_count >= cfg.target_gambar or m.report_page_count >= cfg.target_gambar:
            return "scan", f"Laporan PDF scan ({m.report_page_count} hal, {m.report_image_count} gambar); cek visual disarankan."
        return "scan", f"Laporan PDF scan ({m.report_image_count} gambar)."

    has_hasil = "hasil" in m.detected_sections
    if m.report_image_count >= cfg.target_gambar:
        return "penuh", f"{m.report_image_count} gambar/screenshot terdeteksi (target {cfg.target_gambar})."
    if m.report_image_count >= 1 or has_hasil:
        return "sebagian", (
            f"{m.report_image_count} gambar/screenshot terdeteksi (target {cfg.target_gambar})"
            + (", bagian hasil ditemukan." if has_hasil else ", bagian hasil belum terdeteksi.")
        )
    return "sebagian", "Laporan ada, tetapi gambar/screenshot hasil belum terdeteksi."


def _eval_tier_analisis(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.report_file_count == 0:
        return "kosong", "Tidak ada berkas laporan."
    if m.report_is_scan:
        return "scan", "Laporan berupa PDF scan / gambar tanpa teks terbaca."

    has_analysis = "analisis" in m.detected_sections
    enough_words = m.report_word_count >= cfg.target_report_words
    if has_analysis and enough_words:
        return "penuh", f"Bagian analisis ditemukan ({m.report_word_count} kata)."
    missing_notes = []
    if not has_analysis:
        missing_notes.append("bagian analisis belum terdeteksi")
    if not enough_words:
        missing_notes.append(f"teks {m.report_word_count} kata < target {cfg.target_report_words}")
    return "sebagian", f"Laporan ada ({'; '.join(missing_notes)})."


def _eval_tier_kesimpulan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.report_file_count == 0:
        return "kosong", "Tidak ada berkas laporan."
    if m.report_is_scan:
        return "scan", "Laporan berupa PDF scan / gambar tanpa teks terbaca."

    if "kesimpulan" in m.detected_sections:
        return "penuh", "Bagian kesimpulan ditemukan."
    return "sebagian", "Bagian kesimpulan belum terdeteksi di teks laporan."


def _eval_tier_kelengkapan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[str, str]:
    if m.report_file_count == 0 and m.code_file_count == 0:
        return "kosong", "Tidak ada berkas laporan maupun kode."
    if m.report_file_count == 0:
        return "sebagian", "Berkas laporan belum diunggah."
    if m.report_is_scan:
        return "scan", f"Laporan PDF scan ({m.report_page_count} hal); cek kerapian visual."

    issues: list[str] = []
    if cfg.wajib_berkas_kode and m.code_file_count == 0:
        issues.append("berkas kode wajib belum ada")
    if m.missing_required_files:
        issues.append(f"berkas wajib kurang: {', '.join(m.missing_required_files)}")
    if m.missing_keywords and (cfg.wajib_berkas_kode or m.code_file_count > 0):
        issues.append(f"kata kunci kurang: {', '.join(m.missing_keywords)}")

    sec_count = len(m.detected_sections)
    if not issues and sec_count >= 3:
        return "penuh", f"Laporan lengkap ({sec_count} bagian utama, {m.report_word_count} kata)."
    if issues:
        return "sebagian", f"Laporan ada ({'; '.join(issues)})."
    return "sebagian", f"Laporan ada, baru {sec_count} bagian utama terdeteksi (minimal 3)."


def evaluate_component_tier(
    component: Component,
    metrics: SubmissionMetrics,
    config: AutoGradeConfig,
) -> tuple[str, str, float, str]:
    """Evaluasi satu komponen -> (kategori, tier, skor_poin, alasan).

    tier bernilai: 'penuh' | 'sebagian' | 'scan' | 'kosong'.
    """
    category = classify_component(component.nama)
    rule = config.get_rule(component)

    if not metrics.has_submission:
        return category, "kosong", round_score(rule.skor_kosong), "Tidak ada submission."

    if category == "pendahuluan":
        tier, reason = _eval_tier_pendahuluan(metrics, config)
    elif category == "implementasi":
        tier, reason = _eval_tier_implementasi(metrics, config)
    elif category == "hasil":
        tier, reason = _eval_tier_hasil(metrics, config)
    elif category == "analisis":
        tier, reason = _eval_tier_analisis(metrics, config)
    elif category == "kesimpulan":
        tier, reason = _eval_tier_kesimpulan(metrics, config)
    elif category == "kelengkapan":
        tier, reason = _eval_tier_kelengkapan(metrics, config)
    else:
        tier, reason = _eval_tier_kelengkapan(metrics, config)

    score_map = {
        "penuh": rule.skor_penuh,
        "sebagian": rule.skor_sebagian,
        "scan": rule.skor_scan,
        "kosong": rule.skor_kosong,
    }
    score_val = round_score(score_map.get(tier, rule.skor_kosong))
    return category, tier, score_val, reason


def evaluate_component_ratio(
    component: Component,
    metrics: SubmissionMetrics,
    config: AutoGradeConfig,
) -> tuple[str, float, str]:
    """Wrapper kompatibilitas -> (kategori, rasio 0..1, alasan)."""
    category, _tier, score_val, reason = evaluate_component_tier(component, metrics, config)
    maks = float(component.maks) if float(component.maks) > 0 else 100.0
    return category, round(score_val / maks, 4), reason


def auto_grade_single(
    nim: str,
    submission: dict[str, Any] | None,
    rubric: Rubric,
    praktikum: int | str,
    config: AutoGradeConfig,
    existing_record: dict[str, Any] | None = None,
) -> AutoGradeResult:
    """Hasilkan skor otomatis untuk satu mahasiswa pada satu praktikum."""
    comps = rubric.get_components(praktikum)
    comp_errors = validate_components(comps, label=f"Praktikum {praktikum}")
    if comp_errors:
        raise ValueError(" ".join(comp_errors))

    if existing_record and not config.overwrite_existing:
        return AutoGradeResult(nim=nim, skipped=True, skip_reason="Sudah memiliki nilai.")

    if not submission and not config.grade_missing_as_zero:
        return AutoGradeResult(nim=nim, skipped=True, skip_reason="Tidak mengumpulkan.")

    p_key = str(praktikum)
    metrics = analyze_submission_metrics(submission, config)

    nilai_komponen: dict[str, float] = {}
    rincian: dict[str, dict[str, Any]] = {}
    note_parts: list[str] = ["[Auto-Grader]"]

    for comp in comps:
        category, tier, score_val, reason = evaluate_component_tier(comp, metrics, config)
        maks = float(comp.maks) if float(comp.maks) > 0 else 100.0
        nilai_komponen[comp.nama] = score_val
        rincian[comp.nama] = {
            "kategori": category,
            "tier": tier,
            "rasio": round(score_val / maks, 4),
            "alasan": reason,
        }
        note_parts.append(f"{comp.nama}: {score_val:.2f}/{comp.maks:.0f} [{tier}] ({reason})")

    # Hitung keterlambatan otomatis jika tenggat diisi pada rubrik.
    days_late = 0
    if submission:
        deadline_dt = parse_deadline_dt(rubric.tenggat_per_praktikum.get(p_key))
        submitted_dt = parse_deadline_dt(submission.get("latest_timestamp"))
        days_late = compute_late_days(submitted_dt, deadline_dt)

    denda_frac = compute_late_penalty_fraction(rubric.terlambat, days_late)
    adj_pct = float(existing_record.get("penyesuaian_persen", 0.0)) if isinstance(existing_record, dict) else 0.0
    skor_p, skor_akhir = compute_praktikum_score(
        comps,
        nilai_komponen,
        denda_fraction=denda_frac,
        penyesuaian_fraction=adj_pct / 100.0,
    )

    if metrics.report_is_scan:
        note_parts.append("Catatan: PDF scan terdeteksi, disarankan tinjau ulang secara visual.")
    if metrics.compile_message:
        note_parts.append(metrics.compile_message)

    record = {
        "nilai_komponen": nilai_komponen,
        "hari_terlambat": days_late,
        "denda_persen": round_score(denda_frac * 100.0),
        "penyesuaian_persen": round_score(adj_pct),
        "skor_praktikum": skor_p,
        "skor_akhir": skor_akhir,
        "catatan": " | ".join(note_parts),
        "sumber": "otomatis",
        "rincian_otomatis": rincian,
        "metrik_submission": metrics.to_summary_dict(),
    }
    return AutoGradeResult(nim=nim, skipped=False, record=record)


def auto_grade_batch(
    roster: list[dict[str, Any]],
    active_submissions_by_nim: dict[str, dict[str, Any]],
    rubric: Rubric,
    praktikum: int | str,
    scores_store: dict[str, dict[str, Any]],
    config: AutoGradeConfig,
    progress_callback=None,
) -> dict[str, Any]:
    """Jalankan auto-grader untuk seluruh mahasiswa di roster untuk satu praktikum."""
    p_key = str(praktikum)
    graded_nims: list[str] = []
    skipped_missing: list[str] = []
    skipped_existing: list[str] = []
    scan_warnings: list[str] = []

    total = len(roster)
    for idx, student in enumerate(roster, start=1):
        nim = str(student.get("nim", ""))
        if not nim:
            continue
        sub = active_submissions_by_nim.get(nim)
        existing = (scores_store.get(nim) or {}).get(p_key)

        res = auto_grade_single(
            nim=nim,
            submission=sub,
            rubric=rubric,
            praktikum=praktikum,
            config=config,
            existing_record=existing if isinstance(existing, dict) else None,
        )

        if res.skipped:
            if res.skip_reason == "Tidak mengumpulkan.":
                skipped_missing.append(nim)
            else:
                skipped_existing.append(nim)
        elif res.record is not None:
            scores_store.setdefault(nim, {})[p_key] = res.record
            graded_nims.append(nim)
            if (res.record.get("metrik_submission") or {}).get("report_is_scan"):
                scan_warnings.append(nim)

        if progress_callback and total > 0:
            progress_callback(idx / total)

    return {
        "graded_count": len(graded_nims),
        "graded_nims": graded_nims,
        "skipped_missing_count": len(skipped_missing),
        "skipped_existing_count": len(skipped_existing),
        "scan_warning_nims": scan_warnings,
    }
