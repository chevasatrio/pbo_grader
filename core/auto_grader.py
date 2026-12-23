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
class AutoGradeConfig:
    target_loc: int = 40
    target_report_words: int = 250
    use_javac: bool = False
    grade_missing_as_zero: bool = False
    overwrite_existing: bool = True
    required_keywords: list[str] = field(default_factory=list)
    required_files: list[str] = field(default_factory=list)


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


def _eval_implementasi(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    if m.code_file_count == 0:
        return 0.0, "Tidak ada berkas kode."

    target_loc = max(1, int(cfg.target_loc))
    loc_ratio = min(m.total_loc / target_loc, 1.0)
    struct_ratio = min(len(m.oop_signals) / 4.0, 1.0)

    # Jika kata kunci wajib dikonfigurasi, hitung proporsi yang ditemukan.
    total_kw = len(m.found_keywords) + len(m.missing_keywords)
    if total_kw > 0:
        kw_ratio = len(m.found_keywords) / total_kw
        kw_desc = f"kata kunci {len(m.found_keywords)}/{total_kw}"
    else:
        kw_ratio = struct_ratio
        kw_desc = f"struktur OOP {len(m.oop_signals)}/4"

    # Kompilasi opsional (javac) hanya bila tersedia & aktif.
    if m.compile_success is not None:
        comp_score = 1.0 if m.compile_success else 0.0
        ratio = 0.15 + (0.20 * loc_ratio) + (0.30 * kw_ratio) + (0.15 * struct_ratio) + (0.20 * comp_score)
        comp_desc = "javac lulus" if m.compile_success else "javac error"
    else:
        ratio = 0.20 + (0.25 * loc_ratio) + (0.35 * kw_ratio) + (0.20 * struct_ratio)
        comp_desc = "tanpa compile-check"

    # Jika berkas wajib diatur dan ada yang hilang, beri penyesuaian proporsional maks 10%.
    total_req_f = len(m.found_required_files) + len(m.missing_required_files)
    file_desc = ""
    if total_req_f > 0:
        f_ratio = len(m.found_required_files) / total_req_f
        ratio = ratio * (0.90 + 0.10 * f_ratio)
        file_desc = f", berkas wajib {len(m.found_required_files)}/{total_req_f}"

    ratio = max(0.0, min(1.0, ratio))
    reason = f"{m.code_file_count} berkas kode, {m.total_loc} LOC, {kw_desc}, {comp_desc}{file_desc}."
    return ratio, reason


def _eval_pendahuluan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    if m.report_file_count == 0:
        return 0.0, "Tidak ada berkas laporan."
    if m.report_is_scan:
        return 0.35, "Laporan berupa PDF/gambar scan; teks tidak terbaca otomatis."

    has_intro = "pendahuluan" in m.detected_sections
    has_goal = "tujuan" in m.detected_sections
    sec_score = (0.5 if has_intro else 0.0) + (0.5 if has_goal else 0.0)
    min_words = max(40.0, cfg.target_report_words * 0.4)
    depth_score = min(m.report_word_count / min_words, 1.0)
    ratio = max(0.0, min(1.0, 0.25 + 0.50 * sec_score + 0.25 * depth_score))

    found_lbl = []
    if has_intro:
        found_lbl.append("pendahuluan")
    if has_goal:
        found_lbl.append("tujuan")
    sec_txt = ", ".join(found_lbl) if found_lbl else "bagian tidak terdeteksi"
    return ratio, f"Laporan {m.report_word_count} kata ({sec_txt})."


def _eval_hasil(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    if m.report_file_count == 0:
        if m.code_file_count > 0:
            return 0.20, "Ada kode, namun laporan dan tangkapan layar tidak ditemukan."
        return 0.0, "Tidak ada berkas kode maupun laporan."

    if m.report_is_scan:
        img_bonus = 0.35 if m.report_image_count > 0 else 0.20
        return min(1.0, 0.25 + img_bonus), (
            f"Laporan PDF scan ({m.report_image_count} gambar, {m.report_page_count} hal); cek visual disarankan."
        )

    has_hasil = "hasil" in m.detected_sections
    if m.report_image_count >= 2:
        img_score = 1.0
    elif m.report_image_count == 1:
        img_score = 0.75
    elif has_hasil:
        img_score = 0.40
    else:
        img_score = 0.0

    sec_score = 1.0 if has_hasil else 0.25
    ratio = max(0.0, min(1.0, 0.25 + 0.45 * img_score + 0.30 * sec_score))
    return ratio, (
        f"{m.report_image_count} gambar/screenshot terdeteksi, "
        + ("bagian hasil ditemukan." if has_hasil else "bagian hasil belum terdeteksi.")
    )


def _eval_analisis(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    if m.report_file_count == 0:
        return 0.0, "Tidak ada berkas laporan."
    if m.report_is_scan:
        return 0.30, "Laporan berupa PDF scan; teks analisis tidak terbaca otomatis."

    has_analysis = "analisis" in m.detected_sections
    depth_score = min(m.report_word_count / max(1, int(cfg.target_report_words)), 1.0)
    mentions_class = any(cls in m.report_text_lower for cls in m.identifier_tokens if len(cls) >= 3)
    relevance_score = 1.0 if (m.analysis_term_hits >= 5 or mentions_class) else (m.analysis_term_hits / 5.0)
    sec_score = 1.0 if has_analysis else 0.0

    ratio = max(0.0, min(1.0, 0.15 + 0.45 * sec_score + 0.30 * depth_score + 0.10 * relevance_score))
    return ratio, (
        f"{m.report_word_count} kata, "
        + ("bagian analisis ditemukan" if has_analysis else "bagian analisis belum terdeteksi")
        + f", {m.analysis_term_hits} istilah teknis."
    )


def _eval_kesimpulan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    if m.report_file_count == 0:
        return 0.0, "Tidak ada berkas laporan."
    if m.report_is_scan:
        return 0.30, "Laporan berupa PDF scan; teks kesimpulan tidak terbaca otomatis."

    has_concl = "kesimpulan" in m.detected_sections
    min_words = max(80.0, cfg.target_report_words * 0.6)
    depth_score = min(m.report_word_count / min_words, 1.0)
    ratio = max(0.0, min(1.0, 0.25 + (0.55 if has_concl else 0.0) + 0.20 * depth_score))
    return ratio, (
        "Bagian kesimpulan ditemukan." if has_concl else "Bagian kesimpulan belum terdeteksi."
    )


def _eval_kelengkapan(m: SubmissionMetrics, cfg: AutoGradeConfig) -> tuple[float, str]:
    code_ok = 1.0 if m.code_file_count > 0 else 0.0
    rep_ok = 1.0 if m.report_file_count > 0 else 0.0
    total_req = len(m.found_keywords) + len(m.missing_keywords) + len(m.found_required_files) + len(m.missing_required_files)
    if total_req > 0:
        found_req = len(m.found_keywords) + len(m.found_required_files)
        req_ratio = found_req / total_req
    else:
        req_ratio = 1.0 if (m.code_file_count > 0 and m.report_file_count > 0) else 0.5
    ratio = max(0.0, min(1.0, 0.35 * code_ok + 0.35 * rep_ok + 0.30 * req_ratio))
    return ratio, f"Kode: {'ada' if code_ok else 'tidak'}, Laporan: {'ada' if rep_ok else 'tidak'}."


def evaluate_component_ratio(
    component: Component,
    metrics: SubmissionMetrics,
    config: AutoGradeConfig,
) -> tuple[str, float, str]:
    """Evaluasi satu komponen rubrik -> (kategori, rasio 0..1, alasan)."""
    category = classify_component(component.nama)
    if not metrics.has_submission:
        return category, 0.0, "Tidak ada submission."

    if category == "pendahuluan":
        ratio, reason = _eval_pendahuluan(metrics, config)
    elif category == "implementasi":
        ratio, reason = _eval_implementasi(metrics, config)
    elif category == "hasil":
        ratio, reason = _eval_hasil(metrics, config)
    elif category == "analisis":
        ratio, reason = _eval_analisis(metrics, config)
    elif category == "kesimpulan":
        ratio, reason = _eval_kesimpulan(metrics, config)
    elif category == "kelengkapan":
        ratio, reason = _eval_kelengkapan(metrics, config)
    else:
        impl_r, impl_msg = _eval_implementasi(metrics, config)
        rep_r, rep_msg = _eval_kelengkapan(metrics, config)
        ratio = max(0.0, min(1.0, 0.60 * impl_r + 0.40 * rep_r))
        reason = f"{impl_msg} {rep_msg}".strip()

    return category, round(ratio, 4), reason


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
        category, ratio, reason = evaluate_component_ratio(comp, metrics, config)
        score_val = round_score(ratio * float(comp.maks))
        nilai_komponen[comp.nama] = score_val
        rincian[comp.nama] = {
            "kategori": category,
            "rasio": ratio,
            "alasan": reason,
        }
        note_parts.append(f"{comp.nama}: {score_val:.2f}/{comp.maks:.0f} ({reason})")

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
