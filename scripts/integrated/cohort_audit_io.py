"""Loss-tolerant CSV loading for a provenance audit, with visible quality flags."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from pathlib import Path

CsvRow = Mapping[str | None, str | None]


def read_csv(path: Path) -> tuple[list[str], list[CsvRow], dict[str, bool | int]]:
    """Read a CSV without concealing malformed UTF-8, NUL bytes, or large fields."""
    raw = path.read_bytes()
    try:
        raw.decode("utf-8-sig")
        strict_decode_ok = True
    except UnicodeDecodeError:
        strict_decode_ok = False
    text = raw.decode("utf-8-sig", errors="replace")
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(max(previous_limit, len(raw) + 1))
    try:
        reader = csv.DictReader(io.StringIO(text))
        headers = list(reader.fieldnames or [])
        rows = list(reader)
    finally:
        csv.field_size_limit(previous_limit)
    return (
        headers,
        rows,
        {
            "byte_n": len(raw),
            "nul_byte_n": raw.count(b"\x00"),
            "utf8_strict_decode_ok": strict_decode_ok,
            "replacement_character_n": text.count("\ufffd"),
        },
    )
