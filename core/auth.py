"""Utilitas autentikasi password tunggal untuk PBO Grader (FR-01)."""

from __future__ import annotations

import hmac
from collections.abc import Mapping
from typing import Any


def read_configured_password(secrets: Mapping[str, Any] | None) -> str | None:
    """Ambil APP_PASSWORD dari mapping secrets tanpa melempar exception.

    Mengembalikan None bila secrets belum ada, kunci tidak tersedia,
    atau nilainya kosong setelah dipangkas spasi.
    """
    if secrets is None:
        return None
    try:
        raw = secrets["APP_PASSWORD"]
    except (KeyError, TypeError, FileNotFoundError, RuntimeError):
        return None
    except Exception:
        # StreamlitSecretNotFoundError dan error parsing secrets lain.
        return None

    if not isinstance(raw, str):
        return None
    value = raw.strip()
    return value if value else None


def verify_password(candidate: str, configured: str | None) -> bool:
    """Bandingkan password secara constant-time."""
    if not configured or not isinstance(candidate, str) or not candidate:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), configured.encode("utf-8"))
