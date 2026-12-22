"""Uji unit pemeriksaan kelengkapan dan ekstraksi teks laporan (T7, FR-40..FR-42, FR-47)."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from core.checks import check_submission_completeness, compile_java_syntax_only
from core.report_text import extract_report_text


def test_completeness_keywords_and_required_files(tmp_path: Path) -> None:
    java_file = tmp_path / "Main.java"
    java_file.write_text(
        "import java.util.Scanner;\nclass Main {\n  public static void main(String[] a) {\n"
        "    try { new Scanner(System.in); } catch (Exception e) {}\n  }\n}\n",
        encoding="utf-8",
    )
    md_file = tmp_path / "laporan.md"
    md_file.write_text("# Laporan", encoding="utf-8")

    files = [
        {"rel_path": "Main.java", "abs_path": str(java_file), "ext": ".java", "kind": "code"},
        {"rel_path": "laporan.md", "abs_path": str(md_file), "ext": ".md", "kind": "report"},
    ]
    res = check_submission_completeness(
        files,
        required_keywords=["try", "catch", "Scanner", "PreparedStatement"],
        required_files=["Main.java", "README.md"],
    )

    assert res.code_file_count == 1
    assert res.has_report is True
    assert res.total_loc == 6
    assert set(res.found_keywords) == {"try", "catch", "Scanner"}
    assert res.missing_keywords == ["PreparedStatement"]
    assert res.found_required_files == ["Main.java"]
    assert res.missing_required_files == ["README.md"]


def test_extract_report_markdown_docx_and_corrupt_pdf(tmp_path: Path) -> None:
    md = tmp_path / "lap.md"
    md.write_text("Halo Praktikum PBO", encoding="utf-8")
    r_md = extract_report_text(md)
    assert "Halo Praktikum PBO" in r_md.text
    assert r_md.warning is None

    docx_path = tmp_path / "lap.docx"
    doc = Document()
    doc.add_paragraph("Analisis implementasi exception handling.")
    doc.save(str(docx_path))
    r_docx = extract_report_text(docx_path)
    assert "exception handling" in r_docx.text
    assert r_docx.warning is None

    bad_pdf = tmp_path / "rusak.pdf"
    bad_pdf.write_bytes(b"bukan pdf")
    r_pdf = extract_report_text(bad_pdf)
    assert r_pdf.is_empty
    assert r_pdf.warning is not None


def test_compile_java_graceful_when_no_files(tmp_path: Path) -> None:
    res = compile_java_syntax_only([])
    assert res.success is None
