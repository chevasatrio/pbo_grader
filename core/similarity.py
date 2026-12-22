"""Deteksi kemiripan kode (normalisasi token Pygments + winnowing) dan laporan (TF-IDF).

Mengikuti spesifikasi FR-60 s.d. FR-73 dan AC-05 pada SRS.md.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pygments import lex
from pygments.lexers import HtmlLexer, JavaLexer, JspLexer, SqlLexer
from pygments.token import Comment, Literal, Name, Text, Token
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from core.report_text import extract_report_text, read_text_file_safe

# Identifier bawaan bahasa/pustaka standar (case-sensitive untuk nama class/API)
# agar tidak bertabrakan dengan nama variabel lokal mahasiswa seperti `scanner`, `err`, `list`.
_STANDARD_IDENTIFIERS: frozenset[str] = frozenset(
    {
        "String",
        "System",
        "Object",
        "Scanner",
        "List",
        "ArrayList",
        "LinkedList",
        "Map",
        "HashMap",
        "Set",
        "HashSet",
        "Integer",
        "Double",
        "Float",
        "Long",
        "Boolean",
        "Byte",
        "Character",
        "Math",
        "Exception",
        "RuntimeException",
        "IOException",
        "SQLException",
        "PreparedStatement",
        "Statement",
        "Connection",
        "DriverManager",
        "ResultSet",
        "println",
        "print",
        "printf",
        "main",
        "equals",
        "toString",
        "nextInt",
        "nextDouble",
        "nextLine",
        "Override",
    }
)


@dataclass
class TokenStream:
    tokens: list[tuple[str, int]] = field(default_factory=list)  # (norm_token, line_no)


@dataclass
class FingerprintResult:
    fingerprints: set[int] = field(default_factory=set)
    # hash -> daftar (rel_path, start_line, end_line)
    locations: dict[int, list[tuple[str, int, int]]] = field(default_factory=dict)
    raw_kgram_hashes: set[int] = field(default_factory=set)


def _get_lexer(ext: str):
    ext_low = ext.lower()
    if ext_low == ".java":
        return JavaLexer()
    if ext_low == ".jsp":
        return JspLexer()
    if ext_low == ".html":
        return HtmlLexer()
    if ext_low == ".sql":
        return SqlLexer()
    return JavaLexer()


def tokenize_code(
    source_code: str,
    ext: str,
    normalisasi_identifier: bool = True,
    abaikan_string: bool = False,
) -> TokenStream:
    """Normalisasi kode menjadi deretan token + nomor baris asli (FR-62)."""
    lexer = _get_lexer(ext)
    out: list[tuple[str, int]] = []
    line_no = 1

    for ttype, value in lex(source_code, lexer):
        newlines = value.count("\n")

        if ttype in Comment or ttype in Text:
            line_no += newlines
            continue

        val_stripped = value.strip()
        if not val_stripped:
            line_no += newlines
            continue

        low = val_stripped.lower()
        if ttype in Literal.String:
            norm = "str" if abaikan_string else f"s:{low}"
        elif normalisasi_identifier and ttype in (
            Name,
            Name.Variable,
            Name.Function,
            Name.Attribute,
            Name.Class,
            Name.Namespace,
            Name.Other,
            Name.Label,
            Name.Property,
        ):
            # Pertahankan nama class/API standar (case-sensitive); samakan identifier lokal.
            norm = low if val_stripped in _STANDARD_IDENTIFIERS else "id"
        elif ttype in Token.Keyword:
            norm = low
        else:
            norm = low

        out.append((norm, line_no))
        line_no += newlines

    return TokenStream(tokens=out)


def _hash_kgram(kgram_tokens: list[str]) -> int:
    payload = "\x1f".join(kgram_tokens).encode("utf-8")
    digest = hashlib.blake2b(payload, digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=False)


def winnow_hashes(
    hashes: list[tuple[int, int, int]],
    window_size: int = 4,
) -> list[tuple[int, int, int]]:
    """Algoritma winnowing Schleimer-Wilkerson-Aiken (FR-63).

    Input: daftar (hash_val, start_line, end_line) berurutan.
    Output: subset representatif terpilih per window.
    """
    if not hashes:
        return []
    w = max(1, int(window_size))
    if len(hashes) <= w:
        min_idx = min(range(len(hashes)), key=lambda i: (hashes[i][0], -i))
        return [hashes[min_idx]]

    selected_indices: set[int] = set()
    selected: list[tuple[int, int, int]] = []
    last_min_idx = -1

    for start in range(len(hashes) - w + 1):
        end = start + w
        # Pilih nilai hash minimum paling kanan (tie-break ke indeks terbesar).
        best_idx = start
        best_val = hashes[start][0]
        for idx in range(start + 1, end):
            val = hashes[idx][0]
            if val <= best_val:
                best_val = val
                best_idx = idx
        if best_idx != last_min_idx and best_idx not in selected_indices:
            selected_indices.add(best_idx)
            selected.append(hashes[best_idx])
            last_min_idx = best_idx

    return selected


def fingerprint_files(
    code_files: list[dict[str, Any]],
    k: int = 5,
    w: int = 4,
    normalisasi_identifier: bool = True,
    abaikan_string: bool = False,
    baseline_hashes: set[int] | None = None,
) -> FingerprintResult:
    """Bangun sidik jari winnowing gabungan untuk seluruh berkas kode satu submission."""
    k_val = max(1, int(k))
    w_val = max(1, int(w))
    excluded = baseline_hashes or set()
    result = FingerprintResult()

    for f in code_files:
        abs_path = f.get("abs_path")
        if not abs_path or not Path(str(abs_path)).exists():
            continue
        rel_path = str(f.get("rel_path", Path(str(abs_path)).name))
        ext = str(f.get("ext", Path(str(abs_path)).suffix))
        source = read_text_file_safe(abs_path)
        stream = tokenize_code(
            source,
            ext=ext,
            normalisasi_identifier=normalisasi_identifier,
            abaikan_string=abaikan_string,
        )
        toks = stream.tokens
        if len(toks) < k_val:
            continue

        kgram_entries: list[tuple[int, int, int]] = []
        for idx in range(len(toks) - k_val + 1):
            window_toks = [toks[j][0] for j in range(idx, idx + k_val)]
            h = _hash_kgram(window_toks)
            start_line = toks[idx][1]
            end_line = toks[idx + k_val - 1][1]
            result.raw_kgram_hashes.add(h)
            kgram_entries.append((h, start_line, end_line))

        # Keluarkan k-gram yang cocok dengan baseline sebelum winnowing agar posisi
        # fingerprint yang tersisa tidak tergeser oleh kode starter modul (FR-66).
        filtered_entries = [e for e in kgram_entries if e[0] not in excluded]
        chosen = winnow_hashes(filtered_entries, window_size=w_val)

        for h, s_line, e_line in chosen:
            result.fingerprints.add(h)
            result.locations.setdefault(h, []).append((rel_path, s_line, e_line))

    return result


def build_baseline_hashes(
    baseline_files: list[dict[str, Any]],
    k: int = 5,
    normalisasi_identifier: bool = True,
    abaikan_string: bool = False,
) -> set[int]:
    """Kumpulkan seluruh hash k-gram dari kode contoh/baseline modul (FR-66)."""
    if not baseline_files:
        return set()
    res = fingerprint_files(
        baseline_files,
        k=k,
        w=1,
        normalisasi_identifier=normalisasi_identifier,
        abaikan_string=abaikan_string,
        baseline_hashes=None,
    )
    return res.raw_kgram_hashes


def symmetric_fingerprint_similarity(fp_a: set[int], fp_b: set[int]) -> float:
    """Skor kemiripan dua arah (FR-64) pada skala 0..100."""
    if not fp_a or not fp_b:
        return 0.0
    common = len(fp_a & fp_b)
    prop_ab = common / len(fp_a)
    prop_ba = common / len(fp_b)
    return round(((prop_ab + prop_ba) / 2.0) * 100.0, 2)


def compute_report_similarity_map(
    report_texts: dict[str, str],
) -> dict[tuple[str, str], float]:
    """Kemiripan teks laporan menggunakan TF-IDF cosine + n-gram kata (FR-65)."""
    valid_items = [(nim, txt) for nim, txt in report_texts.items() if txt and txt.strip()]
    if len(valid_items) < 2:
        return {}

    nims = [item[0] for item in valid_items]
    corpus = [item[1] for item in valid_items]
    try:
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True, min_df=1)
        matrix = vectorizer.fit_transform(corpus)
        sim_matrix = cosine_similarity(matrix)
    except ValueError:
        return {}

    scores: dict[tuple[str, str], float] = {}
    for i in range(len(nims)):
        for j in range(i + 1, len(nims)):
            val = round(float(sim_matrix[i, j]) * 100.0, 2)
            scores[(nims[i], nims[j])] = val
            scores[(nims[j], nims[i])] = val
    return scores


def classify_threshold(score: float, ambang_tinjau: float, ambang_mirip: float) -> str:
    if score >= ambang_mirip:
        return "Sangat mirip"
    if score >= ambang_tinjau:
        return "Perlu ditinjau"
    return "Rendah"


def find_similarity_clusters(
    pairs: list[dict[str, Any]],
    threshold: float,
) -> list[list[str]]:
    """Kelompokkan mahasiswa yang saling mirip >= threshold dengan Union-Find (FR-68)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for p in pairs:
        if float(p.get("skor_kode", 0.0)) >= threshold:
            a, b = str(p["nim_a"]), str(p["nim_b"])
            parent.setdefault(a, a)
            parent.setdefault(b, b)
            union(a, b)

    groups: dict[str, list[str]] = {}
    for node in parent:
        groups.setdefault(find(node), []).append(node)

    clusters = [sorted(members) for members in groups.values() if len(members) >= 2]
    clusters.sort(key=lambda g: (-len(g), g[0]))
    return clusters


def _extract_matched_blocks(
    fp_a: FingerprintResult,
    fp_b: FingerprintResult,
) -> list[dict[str, Any]]:
    """Kumpulkan daftar rentang baris cocok untuk sorotan berdampingan (FR-69)."""
    common_hashes = fp_a.fingerprints & fp_b.fingerprints
    ranges_a: dict[str, set[int]] = {}
    ranges_b: dict[str, set[int]] = {}

    for h in common_hashes:
        for rel, s_line, e_line in fp_a.locations.get(h, []):
            target = ranges_a.setdefault(rel, set())
            for ln in range(s_line, e_line + 1):
                target.add(ln)
        for rel, s_line, e_line in fp_b.locations.get(h, []):
            target = ranges_b.setdefault(rel, set())
            for ln in range(s_line, e_line + 1):
                target.add(ln)

    return [
        {
            "file_a": sorted(ranges_a.items()),
            "file_b": sorted(ranges_b.items()),
            "common_fingerprints": len(common_hashes),
        }
    ] if common_hashes else []


def run_similarity_analysis(
    active_submissions_by_nim: dict[str, dict[str, Any]],
    roster_by_nim: dict[str, dict[str, Any]],
    k: int = 5,
    w: int = 4,
    ambang_tinjau: float = 70.0,
    ambang_mirip: float = 85.0,
    normalisasi_identifier: bool = True,
    abaikan_string: bool = False,
    baseline_files: list[dict[str, Any]] | None = None,
    archive_submissions: list[dict[str, Any]] | None = None,
    progress_callback=None,
) -> dict[str, Any]:
    """Jalankan analisis kemiripan penuh untuk satu praktikum (FR-60..FR-69, FR-73)."""
    nims = sorted(active_submissions_by_nim.keys())
    baseline_hashes = build_baseline_hashes(
        baseline_files or [],
        k=k,
        normalisasi_identifier=normalisasi_identifier,
        abaikan_string=abaikan_string,
    )

    fp_by_nim: dict[str, FingerprintResult] = {}
    report_texts: dict[str, str] = {}

    for nim in nims:
        sub = active_submissions_by_nim[nim]
        files = sub.get("files") or []
        code_files = [f for f in files if f.get("kind") == "code"]
        report_files = [f for f in files if f.get("kind") == "report"]

        fp_by_nim[nim] = fingerprint_files(
            code_files,
            k=k,
            w=w,
            normalisasi_identifier=normalisasi_identifier,
            abaikan_string=abaikan_string,
            baseline_hashes=baseline_hashes,
        )

        # Gabungkan teks laporan untuk TF-IDF (skip kosong/scan).
        texts: list[str] = []
        for rf in report_files:
            ap = rf.get("abs_path")
            if ap and Path(str(ap)).exists():
                ext_rep = extract_report_text(ap)
                if not ext_rep.is_empty:
                    texts.append(ext_rep.text)
        if texts:
            report_texts[nim] = "\n\n".join(texts)

    report_sim_map = compute_report_similarity_map(report_texts)

    total_pairs = len(nims) * (len(nims) - 1) // 2
    pairs: list[dict[str, Any]] = []
    done = 0

    for i in range(len(nims)):
        for j in range(i + 1, len(nims)):
            nim_a, nim_b = nims[i], nims[j]
            fp_a, fp_b = fp_by_nim[nim_a], fp_by_nim[nim_b]
            code_score = symmetric_fingerprint_similarity(fp_a.fingerprints, fp_b.fingerprints)
            rep_score = report_sim_map.get((nim_a, nim_b))
            matched_lines_a: dict[str, list[int]] = {}
            matched_lines_b: dict[str, list[int]] = {}
            if code_score > 0:
                blocks = _extract_matched_blocks(fp_a, fp_b)
                if blocks:
                    matched_lines_a = {fn: sorted(lns) for fn, lns in blocks[0]["file_a"]}
                    matched_lines_b = {fn: sorted(lns) for fn, lns in blocks[0]["file_b"]}

            pairs.append(
                {
                    "pair_key": f"{nim_a}__{nim_b}",
                    "nim_a": nim_a,
                    "nama_a": str((roster_by_nim.get(nim_a) or {}).get("nama", nim_a)),
                    "nim_b": nim_b,
                    "nama_b": str((roster_by_nim.get(nim_b) or {}).get("nama", nim_b)),
                    "skor_kode": code_score,
                    "skor_laporan": rep_score,
                    "status_ambang": classify_threshold(code_score, ambang_tinjau, ambang_mirip),
                    "matched_lines_a": matched_lines_a,
                    "matched_lines_b": matched_lines_b,
                    "common_fingerprints": len(fp_a.fingerprints & fp_b.fingerprints),
                    "label": "Belum ditinjau",
                    "catatan": "",
                }
            )
            done += 1
            if progress_callback and total_pairs > 0:
                progress_callback(done / total_pairs)

    pairs.sort(key=lambda item: (-float(item["skor_kode"]), item["nim_a"], item["nim_b"]))
    clusters = find_similarity_clusters(pairs, threshold=ambang_tinjau)

    # Opsional: bandingkan dengan ZIP arsip semester lalu (FR-73).
    archive_pairs: list[dict[str, Any]] = []
    if archive_submissions:
        arc_fps: list[tuple[str, FingerprintResult]] = []
        for arc in archive_submissions:
            arc_files = [f for f in (arc.get("files") or []) if f.get("kind") == "code"]
            if not arc_files:
                continue
            arc_fps.append(
                (
                    str(arc.get("source_name", arc.get("submission_id", "arsip"))),
                    fingerprint_files(
                        arc_files,
                        k=k,
                        w=w,
                        normalisasi_identifier=normalisasi_identifier,
                        abaikan_string=abaikan_string,
                        baseline_hashes=baseline_hashes,
                    ),
                )
            )
        for nim in nims:
            for arc_name, arc_fp in arc_fps:
                score = symmetric_fingerprint_similarity(fp_by_nim[nim].fingerprints, arc_fp.fingerprints)
                if score >= ambang_tinjau:
                    archive_pairs.append(
                        {
                            "nim": nim,
                            "nama": str((roster_by_nim.get(nim) or {}).get("nama", nim)),
                            "arsip": arc_name,
                            "skor_kode": score,
                            "status_ambang": classify_threshold(score, ambang_tinjau, ambang_mirip),
                        }
                    )
        archive_pairs.sort(key=lambda item: -float(item["skor_kode"]))

    return {
        "nims": nims,
        "pairs": pairs,
        "clusters": clusters,
        "archive_pairs": archive_pairs,
        "baseline_kgrams": len(baseline_hashes),
        "params": {
            "k": k,
            "w": w,
            "ambang_tinjau": ambang_tinjau,
            "ambang_mirip": ambang_mirip,
            "normalisasi_identifier": normalisasi_identifier,
            "abaikan_string": abaikan_string,
        },
    }
