"""Ekstraksi teks laporan praktikum dari PDF, DOCX, dan MD (FR-42, FR-65)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from docx import Document
from pypdf import PdfReader


@dataclass
class ExtractedReport:
    text: str
    page_count: int | None = None
    warning: str | None = None

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()


def read_text_file_safe(path: str | Path) -> str:
    """Baca berkas teks (kode atau markdown) dengan fallback encoding aman."""
    target = Path(path)
    raw = target.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract_report_text(path: str | Path) -> ExtractedReport:
    """Ekstrak teks dari berkas .pdf, .docx, atau .md tanpa crash pada PDF hasil scan."""
    target = Path(path)
    if not target.exists():
        return ExtractedReport(text="", warning=f"Berkas tidak ditemukan: {target.name}")

    ext = target.suffix.lower()

    if ext == ".md":
        try:
            content = read_text_file_safe(target)
            warning = "Berkas laporan Markdown kosong." if not content.strip() else None
            return ExtractedReport(text=content, page_count=None, warning=warning)
        except Exception as exc:
            return ExtractedReport(
                text="",
                warning=f"Gagal membaca berkas Markdown '{target.name}': {exc}",
            )

    if ext == ".pdf":
        try:
            reader = PdfReader(str(target))
            if getattr(reader, "is_encrypted", False):
                return ExtractedReport(
                    text="",
                    page_count=len(reader.pages),
                    warning=f"PDF '{target.name}' terenkripsi/berpassword sehingga teks tidak dapat dibaca.",
                )
            pages_text: list[str] = []
            for page in reader.pages:
                try:
                    t = page.extract_text() or ""
                except Exception:
                    t = ""
                if t.strip():
                    pages_text.append(t)
            combined = "\n\n".join(pages_text).strip()
            warning = None
            if not combined:
                warning = (
                    f"PDF '{target.name}' tidak mengandung teks yang dapat diekstrak "
                    "(kemungkinan hasil scan atau gambar)."
                )
            return ExtractedReport(
                text=combined,
                page_count=len(reader.pages),
                warning=warning,
            )
        except Exception:
            return ExtractedReport(
                text="",
                warning=f"Gagal membuka PDF '{target.name}'. Berkas mungkin rusak.",
            )

    if ext == ".docx":
        try:
            doc = Document(str(target))
            parts: list[str] = []
            for p in doc.paragraphs:
                if p.text.strip():
                    parts.append(p.text)
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            combined = "\n".join(parts).strip()
            warning = (
                f"DOCX '{target.name}' tidak mengandung teks (mungkin hanya berisi gambar)."
                if not combined
                else None
            )
            return ExtractedReport(text=combined, page_count=None, warning=warning)
        except Exception:
            return ExtractedReport(
                text="",
                warning=f"Gagal membuka DOCX '{target.name}'. Berkas mungkin rusak.",
            )

    return ExtractedReport(
        text="",
        warning=f"Format laporan '{ext}' tidak didukung untuk ekstraksi teks.",
    )
