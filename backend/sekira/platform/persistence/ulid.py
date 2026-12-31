"""Canonical ID generation using ULID suffixes and documented prefixes."""

from __future__ import annotations

from ulid import ULID


def new_id(prefix: str) -> str:
    if not prefix or not prefix[0].isalpha() or not prefix.islower():
        raise ValueError(f"Prefix ID tidak valid: {prefix!r}")
    return f"{prefix}_{ULID()}"
