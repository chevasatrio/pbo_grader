"""Uji unit ekstraksi ZIP aman (T3, FR-31..FR-33, AC-04)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from core.ingest import IngestLimits, UnsafeZipError, extract_submissions_zip
from tools.make_sample_data import build_sample_submissions_zip, build_zip_slip_sample


def test_extract_sample_zip_nested_and_ignores_junk(tmp_path: Path) -> None:
    zip_path = build_sample_submissions_zip(tmp_path / "subs.zip")
    res = extract_submissions_zip(zip_path.read_bytes(), tmp_path / "out")

    assert res.nested_zips_extracted >= 2
    assert res.ignored_files >= 3
    names = [s.source_name for s in res.submissions]
    assert "900000000001_MahasiswaContoh01" in names
    assert "900000000002_MahasiswaContoh02" in names
    assert "999999999999_OrangAsing" in names
    assert "__MACOSX" not in names


def test_ac04_rejects_zip_slip_and_writes_nothing_outside(tmp_path: Path) -> None:
    slip_zip = build_zip_slip_sample(tmp_path / "evil.zip")
    sandbox = tmp_path / "sandbox" / "extract"
    evil_target = tmp_path / "sandbox" / "evil.txt"

    with pytest.raises(UnsafeZipError, match=r"\.\./"):
        extract_submissions_zip(slip_zip.read_bytes(), sandbox)

    assert not evil_target.exists()
    assert not sandbox.exists()


def test_rejects_absolute_path_and_file_count_limit(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("/etc/passwd.java", "class Evil {}")
    with pytest.raises(UnsafeZipError, match="absolut"):
        extract_submissions_zip(buf.getvalue(), tmp_path / "abs")

    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w") as zf:
        for i in range(10):
            zf.writestr(f"900000000001_A/File{i}.java", f"class F{i} {{}}")
    with pytest.raises(UnsafeZipError, match="Jumlah berkas"):
        extract_submissions_zip(
            buf2.getvalue(),
            tmp_path / "many",
            limits=IngestLimits(max_files=5),
        )


def test_rejects_total_size_limit_streaming(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("900000000001_A/Big.java", "A" * 50000)
    with pytest.raises(UnsafeZipError, match="batas ukuran"):
        extract_submissions_zip(
            buf.getvalue(),
            tmp_path / "big",
            limits=IngestLimits(max_single_file_bytes=10000, max_total_bytes=20000),
        )


def test_rejects_corrupt_zip(tmp_path: Path) -> None:
    with pytest.raises(UnsafeZipError, match="ZIP"):
        extract_submissions_zip(b"bukan zip", tmp_path / "corrupt")
