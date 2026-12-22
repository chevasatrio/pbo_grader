"""Ekstraksi ZIP submission mahasiswa secara aman (FR-31, FR-32, FR-33, FR-38, AC-04)."""

from __future__ import annotations

import io
import os
import re
import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

CODE_EXTENSIONS: frozenset[str] = frozenset({".java", ".jsp", ".html", ".sql"})
REPORT_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx", ".md"})
ALLOWED_EXTENSIONS: frozenset[str] = CODE_EXTENSIONS | REPORT_EXTENSIONS

IGNORED_DIR_NAMES: frozenset[str] = frozenset(
    {
        "__macosx",
        ".git",
        ".svn",
        ".idea",
        ".vscode",
        "target",
        "nbproject",
        "node_modules",
        "__pycache__",
        "build",
        "dist",
    }
)
IGNORED_FILE_NAMES: frozenset[str] = frozenset({".ds_store", "thumbs.db", "desktop.ini"})

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


class UnsafeZipError(ValueError):
    """Dilempar saat ZIP mengandung path berbahaya, symlink, atau melewati batas keamanan."""


@dataclass
class IngestLimits:
    max_files: int = 2000
    max_total_bytes: int = 100 * 1024 * 1024  # 100 MB setelah ekstrak
    max_single_file_bytes: int = 20 * 1024 * 1024  # 20 MB per berkas
    max_nested_depth: int = 3


@dataclass
class ExtractedFile:
    rel_path: str
    abs_path: str
    ext: str
    size_bytes: int
    kind: str  # "code" | "report"
    modified_at: str | None = None


@dataclass
class RawSubmission:
    submission_id: str
    source_name: str
    root_dir: str
    files: list[ExtractedFile] = field(default_factory=list)
    latest_timestamp: str | None = None
    ignored_count: int = 0

    @property
    def code_files(self) -> list[ExtractedFile]:
        return [f for f in self.files if f.kind == "code"]

    @property
    def report_files(self) -> list[ExtractedFile]:
        return [f for f in self.files if f.kind == "report"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "submission_id": self.submission_id,
            "source_name": self.source_name,
            "root_dir": self.root_dir,
            "files": [
                {
                    "rel_path": f.rel_path,
                    "abs_path": f.abs_path,
                    "ext": f.ext,
                    "size_bytes": f.size_bytes,
                    "kind": f.kind,
                    "modified_at": f.modified_at,
                }
                for f in self.files
            ],
            "latest_timestamp": self.latest_timestamp,
            "ignored_count": self.ignored_count,
        }


@dataclass
class IngestResult:
    extract_root: str
    submissions: list[RawSubmission] = field(default_factory=list)
    ignored_files: int = 0
    nested_zips_extracted: int = 0
    total_files_extracted: int = 0
    total_bytes_extracted: int = 0
    warnings: list[str] = field(default_factory=list)


class _ExtractionBudget:
    def __init__(self, limits: IngestLimits) -> None:
        self.limits = limits
        self.file_count = 0
        self.total_bytes = 0
        self.ignored_count = 0
        self.nested_zips = 0


def _sanitize_member_name(raw_name: str) -> list[str]:
    """Validasi path entry ZIP terhadap zip slip / absolute path / drive prefix."""
    if "\x00" in raw_name:
        raise UnsafeZipError(f"Path ZIP mengandung karakter null: {raw_name!r}")

    normalized = raw_name.replace("\\", "/")
    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise UnsafeZipError(f"Path absolut di dalam ZIP ditolak: {raw_name}")

    posix = PurePosixPath(normalized)
    parts: list[str] = []
    for part in posix.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise UnsafeZipError(f"Path traversal (../) di dalam ZIP ditolak: {raw_name}")
        if _WINDOWS_DRIVE_RE.match(part):
            raise UnsafeZipError(f"Path drive Windows di dalam ZIP ditolak: {raw_name}")
        parts.append(part)
    return parts


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _should_ignore(parts: list[str]) -> bool:
    if not parts:
        return True
    for part in parts[:-1]:
        if part.lower() in IGNORED_DIR_NAMES:
            return True
    filename = parts[-1].lower()
    if filename in IGNORED_FILE_NAMES or filename.startswith("._"):
        return True
    return False


def _zip_info_to_iso(info: zipfile.ZipInfo) -> str | None:
    try:
        dt = datetime(*info.date_time)
    except Exception:
        return None
    if dt.year < 1990:
        return None
    return dt.isoformat(timespec="seconds")


def _safe_join(base_dir: Path, parts: list[str]) -> Path:
    resolved_base = base_dir.resolve()
    candidate = (resolved_base.joinpath(*parts)).resolve()
    if not candidate.is_relative_to(resolved_base):
        raise UnsafeZipError(
            f"Path keluar dari direktori tujuan (zip slip) ditolak: {'/'.join(parts)}"
        )
    return candidate


def _extract_stream_to_file(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    dest_path: Path,
    budget: _ExtractionBudget,
) -> int:
    """Baca stream berkas bertahap sambil memeriksa batas byte nyata (anti zip bomb)."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    chunk_size = 64 * 1024

    with zf.open(info, "r") as src, dest_path.open("wb") as dst:
        while True:
            chunk = src.read(chunk_size)
            if not chunk:
                break
            written += len(chunk)
            budget.total_bytes += len(chunk)
            if written > budget.limits.max_single_file_bytes:
                dst.close()
                dest_path.unlink(missing_ok=True)
                raise UnsafeZipError(
                    f"Berkas '{info.filename}' melebihi batas ukuran per berkas "
                    f"({budget.limits.max_single_file_bytes // (1024 * 1024)} MB)."
                )
            if budget.total_bytes > budget.limits.max_total_bytes:
                dst.close()
                dest_path.unlink(missing_ok=True)
                raise UnsafeZipError(
                    f"Total ukuran hasil ekstraksi melebihi batas "
                    f"({budget.limits.max_total_bytes // (1024 * 1024)} MB)."
                )
            dst.write(chunk)
    return written


def _extract_zip_recursive(
    zf: zipfile.ZipFile,
    dest_dir: Path,
    budget: _ExtractionBudget,
    depth: int,
    file_timestamps: dict[str, str],
    warnings: list[str],
    allowed_exts: frozenset[str] = ALLOWED_EXTENSIONS,
) -> None:
    if depth > budget.limits.max_nested_depth:
        raise UnsafeZipError(
            f"Kedalaman ZIP bersarang melebihi batas ({budget.limits.max_nested_depth})."
        )

    for info in zf.infolist():
        if _is_symlink(info):
            raise UnsafeZipError(f"Symlink di dalam ZIP ditolak: {info.filename}")

        parts = _sanitize_member_name(info.filename)
        if not parts:
            continue

        # Direktori
        if info.is_dir() or info.filename.endswith(("/", "\\")):
            continue

        if _should_ignore(parts):
            budget.ignored_count += 1
            continue

        ext = Path(parts[-1]).suffix.lower()

        if ext == ".zip":
            if depth >= budget.limits.max_nested_depth:
                warnings.append(
                    f"ZIP bersarang dilewati karena melewati batas kedalaman "
                    f"({budget.limits.max_nested_depth}): {'/'.join(parts)}"
                )
                budget.ignored_count += 1
                continue

            budget.nested_zips += 1
            # Simpan bytes ZIP bersarang sementara dengan batas single_file_bytes.
            nested_buf = io.BytesIO()
            read_total = 0
            with zf.open(info, "r") as src:
                while True:
                    chunk = src.read(64 * 1024)
                    if not chunk:
                        break
                    read_total += len(chunk)
                    budget.total_bytes += len(chunk)
                    if read_total > budget.limits.max_single_file_bytes:
                        raise UnsafeZipError(
                            f"ZIP bersarang '{info.filename}' melebihi batas ukuran per berkas."
                        )
                    if budget.total_bytes > budget.limits.max_total_bytes:
                        raise UnsafeZipError(
                            "Total ukuran ekstraksi melebihi batas (anti zip bomb)."
                        )
                    nested_buf.write(chunk)
            nested_buf.seek(0)

            nested_folder_name = Path(parts[-1]).stem
            nested_target = _safe_join(dest_dir, parts[:-1] + [nested_folder_name])
            try:
                with zipfile.ZipFile(nested_buf, "r") as inner_zf:
                    _extract_zip_recursive(
                        inner_zf,
                        nested_target,
                        budget,
                        depth + 1,
                        file_timestamps,
                        warnings,
                        allowed_exts=allowed_exts,
                    )
            except zipfile.BadZipFile:
                warnings.append(
                    f"ZIP bersarang rusak dan dilewati: {'/'.join(parts)}"
                )
                budget.ignored_count += 1
            continue

        if ext not in allowed_exts:
            budget.ignored_count += 1
            continue

        budget.file_count += 1
        if budget.file_count > budget.limits.max_files:
            raise UnsafeZipError(
                f"Jumlah berkas di dalam ZIP melebihi batas ({budget.limits.max_files})."
            )

        dest_path = _safe_join(dest_dir, parts)
        _extract_stream_to_file(zf, info, dest_path, budget)
        ts = _zip_info_to_iso(info)
        if ts:
            file_timestamps[str(dest_path)] = ts


def _collect_submission_files(
    root: Path,
    file_timestamps: dict[str, str],
) -> tuple[list[ExtractedFile], str | None]:
    extracted: list[ExtractedFile] = []
    latest_ts: str | None = None

    for dirpath, _dirnames, filenames in os.walk(root):
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            ext = fpath.suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue
            rel = fpath.relative_to(root).as_posix()
            kind = "code" if ext in CODE_EXTENSIONS else "report"
            size = fpath.stat().st_size
            ts = file_timestamps.get(str(fpath))
            if ts and (latest_ts is None or ts > latest_ts):
                latest_ts = ts
            extracted.append(
                ExtractedFile(
                    rel_path=rel,
                    abs_path=str(fpath),
                    ext=ext,
                    size_bytes=size,
                    kind=kind,
                    modified_at=ts,
                )
            )
    extracted.sort(key=lambda f: f.rel_path)
    return extracted, latest_ts


def _unwrap_single_root(extract_root: Path) -> Path:
    """Jika seluruh isi ZIP terbungkus dalam satu folder induk (bukan folder NIM), masuk satu level."""
    nim_re = re.compile(r"(?<!\d)\d{12}(?!\d)")
    current = extract_root
    for _ in range(2):
        children = [p for p in current.iterdir() if p.name.lower() not in IGNORED_DIR_NAMES]
        dirs = [p for p in children if p.is_dir()]
        files = [p for p in children if p.is_file()]
        if len(dirs) == 1 and not files and not nim_re.search(dirs[0].name):
            # Jika satu folder induk itu berisi banyak subfolder/submission, buka satu level.
            inner_dirs = [p for p in dirs[0].iterdir() if p.is_dir()]
            if len(inner_dirs) >= 1:
                current = dirs[0]
                continue
        break
    return current


def extract_submissions_zip(
    zip_bytes: bytes,
    target_root: Path,
    limits: IngestLimits | None = None,
) -> IngestResult:
    """Ekstrak ZIP utama praktikum ke target_root dan kelompokkan per mahasiswa.

    Bila terjadi pelanggaran keamanan (zip slip, zip bomb, jumlah berkas berlebih),
    target_root dibersihkan dan UnsafeZipError dilempar (AC-04).
    """
    active_limits = limits or IngestLimits()
    if not zip_bytes:
        raise UnsafeZipError("Berkas ZIP kosong.")

    if target_root.exists():
        shutil.rmtree(target_root, ignore_errors=True)
    target_root.mkdir(parents=True, exist_ok=True)

    budget = _ExtractionBudget(active_limits)
    file_timestamps: dict[str, str] = {}
    warnings: list[str] = []

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            _extract_zip_recursive(
                zf,
                target_root,
                budget,
                depth=0,
                file_timestamps=file_timestamps,
                warnings=warnings,
            )
    except UnsafeZipError:
        shutil.rmtree(target_root, ignore_errors=True)
        raise
    except zipfile.BadZipFile as exc:
        shutil.rmtree(target_root, ignore_errors=True)
        raise UnsafeZipError(
            "Berkas bukan ZIP yang valid atau berkas rusak."
        ) from exc

    container = _unwrap_single_root(target_root)
    submissions: list[RawSubmission] = []

    sub_dirs = sorted(p for p in container.iterdir() if p.is_dir())
    loose_files = sorted(p for p in container.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS)

    for idx, sdir in enumerate(sub_dirs, start=1):
        files, latest_ts = _collect_submission_files(sdir, file_timestamps)
        if not files:
            continue
        submissions.append(
            RawSubmission(
                submission_id=f"sub_{idx:03d}",
                source_name=sdir.name,
                root_dir=str(sdir),
                files=files,
                latest_timestamp=latest_ts,
            )
        )

    # Berkas lepas di tingkat atas (mis. 900000000001_Nama.java) diperlakukan satu per berkas.
    for offset, lfile in enumerate(loose_files, start=len(submissions) + 1):
        ext = lfile.suffix.lower()
        ts = file_timestamps.get(str(lfile))
        submissions.append(
            RawSubmission(
                submission_id=f"sub_{offset:03d}",
                source_name=lfile.name,
                root_dir=str(container),
                files=[
                    ExtractedFile(
                        rel_path=lfile.name,
                        abs_path=str(lfile),
                        ext=ext,
                        size_bytes=lfile.stat().st_size,
                        kind="code" if ext in CODE_EXTENSIONS else "report",
                        modified_at=ts,
                    )
                ],
                latest_timestamp=ts,
            )
        )

    return IngestResult(
        extract_root=str(target_root),
        submissions=submissions,
        ignored_files=budget.ignored_count,
        nested_zips_extracted=budget.nested_zips,
        total_files_extracted=budget.file_count,
        total_bytes_extracted=budget.total_bytes,
        warnings=warnings,
    )


def extract_code_only_zip(
    zip_bytes: bytes,
    target_root: Path,
    limits: IngestLimits | None = None,
) -> IngestResult:
    """Ekstrak ZIP berisi berkas kode saja (untuk baseline FR-66 atau arsip FR-73)."""
    active_limits = limits or IngestLimits()
    if target_root.exists():
        shutil.rmtree(target_root, ignore_errors=True)
    target_root.mkdir(parents=True, exist_ok=True)

    budget = _ExtractionBudget(active_limits)
    file_timestamps: dict[str, str] = {}
    warnings: list[str] = []

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            _extract_zip_recursive(
                zf,
                target_root,
                budget,
                depth=0,
                file_timestamps=file_timestamps,
                warnings=warnings,
                allowed_exts=CODE_EXTENSIONS,
            )
    except UnsafeZipError:
        shutil.rmtree(target_root, ignore_errors=True)
        raise
    except zipfile.BadZipFile as exc:
        shutil.rmtree(target_root, ignore_errors=True)
        raise UnsafeZipError("Berkas baseline/arsip bukan ZIP yang valid.") from exc

    container = _unwrap_single_root(target_root)
    submissions: list[RawSubmission] = []
    sub_dirs = sorted(p for p in container.iterdir() if p.is_dir())
    if sub_dirs:
        for idx, sdir in enumerate(sub_dirs, start=1):
            files, latest_ts = _collect_submission_files(sdir, file_timestamps)
            code_only = [f for f in files if f.kind == "code"]
            if code_only:
                submissions.append(
                    RawSubmission(
                        submission_id=f"arc_{idx:03d}",
                        source_name=sdir.name,
                        root_dir=str(sdir),
                        files=code_only,
                        latest_timestamp=latest_ts,
                    )
                )
    else:
        files, latest_ts = _collect_submission_files(container, file_timestamps)
        code_only = [f for f in files if f.kind == "code"]
        if code_only:
            submissions.append(
                RawSubmission(
                    submission_id="arc_001",
                    source_name=container.name,
                    root_dir=str(container),
                    files=code_only,
                    latest_timestamp=latest_ts,
                )
            )

    return IngestResult(
        extract_root=str(target_root),
        submissions=submissions,
        ignored_files=budget.ignored_count,
        nested_zips_extracted=budget.nested_zips,
        total_files_extracted=budget.file_count,
        total_bytes_extracted=budget.total_bytes,
        warnings=warnings,
    )
