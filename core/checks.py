"""Pemeriksaan kelengkapan otomatis dan kompilasi Java opsional (FR-40, FR-41, FR-47).

PENTING: Aplikasi ini TIDAK PERNAH menjalankan kode mahasiswa. Kompilasi opsional
(FR-47) hanya memanggil `javac` dengan batas waktu untuk memeriksa error sintaks.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.report_text import read_text_file_safe


@dataclass
class CompletenessResult:
    total_files: int
    code_file_count: int
    report_file_count: int
    total_loc: int
    has_report: bool
    found_keywords: list[str] = field(default_factory=list)
    missing_keywords: list[str] = field(default_factory=list)
    found_required_files: list[str] = field(default_factory=list)
    missing_required_files: list[str] = field(default_factory=list)


@dataclass
class CompileCheckResult:
    available: bool
    success: bool | None
    message: str
    stderr: str = ""
    files_checked: int = 0


def count_lines_of_code(text: str) -> int:
    """Hitung baris kode non-kosong."""
    return sum(1 for line in text.splitlines() if line.strip())


def check_submission_completeness(
    files: list[dict[str, Any]],
    required_keywords: list[str] | None = None,
    required_files: list[str] | None = None,
) -> CompletenessResult:
    """Ringkas berkas submission dan cek kata kunci/berkas wajib sebagai saran (FR-40, FR-41)."""
    code_files = [f for f in files if f.get("kind") == "code"]
    report_files = [f for f in files if f.get("kind") == "report"]

    combined_code_parts: list[str] = []
    total_loc = 0
    for f in code_files:
        abs_path = f.get("abs_path")
        if abs_path and Path(abs_path).exists():
            content = read_text_file_safe(abs_path)
            total_loc += count_lines_of_code(content)
            combined_code_parts.append(content)
    combined_code = "\n".join(combined_code_parts)

    found_kw: list[str] = []
    missing_kw: list[str] = []
    for kw in required_keywords or []:
        token = str(kw).strip()
        if not token:
            continue
        if re.search(rf"\b{re.escape(token)}\b", combined_code):
            found_kw.append(token)
        elif token in combined_code:
            found_kw.append(token)
        else:
            missing_kw.append(token)

    rel_names_lower = [Path(str(f.get("rel_path", ""))).name.lower() for f in files]
    found_files: list[str] = []
    missing_files: list[str] = []
    for req in required_files or []:
        req_clean = str(req).strip()
        if not req_clean:
            continue
        if req_clean.lower() in rel_names_lower:
            found_files.append(req_clean)
        else:
            missing_files.append(req_clean)

    return CompletenessResult(
        total_files=len(files),
        code_file_count=len(code_files),
        report_file_count=len(report_files),
        total_loc=total_loc,
        has_report=len(report_files) > 0,
        found_keywords=found_kw,
        missing_keywords=missing_kw,
        found_required_files=found_files,
        missing_required_files=missing_files,
    )


def is_javac_available() -> bool:
    return shutil.which("javac") is not None


def compile_java_syntax_only(
    files: list[dict[str, Any]],
    timeout_seconds: int = 10,
) -> CompileCheckResult:
    """Kompilasi berkas .java hanya untuk memeriksa error sintaks (FR-47).

    Tidak pernah menjalankan `java` ataupun kode mahasiswa.
    """
    javac_bin = shutil.which("javac")
    if javac_bin is None:
        return CompileCheckResult(
            available=False,
            success=None,
            message=(
                "Compiler Java (`javac`) tidak tersedia di lingkungan ini. "
                "Untuk Streamlit Community Cloud, tambahkan `default-jdk-headless` di `packages.txt`."
            ),
        )

    java_paths = [
        str(f["abs_path"])
        for f in files
        if str(f.get("ext", "")).lower() == ".java"
        and f.get("abs_path")
        and Path(str(f["abs_path"])).exists()
    ]
    if not java_paths:
        return CompileCheckResult(
            available=True,
            success=None,
            message="Tidak ada berkas .java pada submission ini.",
        )

    with tempfile.TemporaryDirectory(prefix="pbo_javac_") as out_dir:
        cmd = [javac_bin, "-Xlint:none", "-encoding", "UTF-8", "-d", out_dir, *java_paths]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=False,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CompileCheckResult(
                available=True,
                success=False,
                message=f"Kompilasi melewati batas waktu ({timeout_seconds} detik).",
                files_checked=len(java_paths),
            )
        except Exception as exc:
            return CompileCheckResult(
                available=True,
                success=False,
                message=f"Gagal menjalankan javac: {exc}",
                files_checked=len(java_paths),
            )

    if proc.returncode == 0:
        return CompileCheckResult(
            available=True,
            success=True,
            message=f"Kompilasi berhasil tanpa error sintaks ({len(java_paths)} berkas .java).",
            files_checked=len(java_paths),
        )

    return CompileCheckResult(
        available=True,
        success=False,
        message=f"Ditemukan error kompilasi ({len(java_paths)} berkas .java).",
        stderr=(proc.stderr or proc.stdout or "").strip(),
        files_checked=len(java_paths),
    )
