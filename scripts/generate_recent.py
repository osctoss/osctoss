"""Pure native-Markdown renderer for Phase H2 Recent Development Activity.

Reads a validated schema v2 normalized snapshot and renders up to 3 most recently
pushed eligible public non-fork non-archived repositories as a plain Markdown list.
Fails clearly on schema v1 snapshots (where recent_development metadata is absent)
and refuses to overwrite protected repository files (including README.md in H2).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from scripts.github_data import (
    SCHEMA_VERSION,
    DataValidationError,
    atomic_write_if_changed,
    validate_normalized_data,
    validate_output_path,
)

EMPTY_STATE = "No eligible recently pushed public repositories.\n"


def _escape_md_label(text: str) -> str:
    """Escape Markdown inline syntax characters so untrusted labels cannot inject links or markup."""
    out = text
    for ch in ("\\", "[", "]", "*", "_", "`", "<", ">"):
        out = out.replace(ch, f"\\{ch}")
    return out


def render_recent_development_markdown(data: dict[str, Any]) -> str:
    """Render deterministic native Markdown list for Recent Development Activity."""
    validate_normalized_data(data)
    if data["schema_version"] != SCHEMA_VERSION:
        raise DataValidationError(
            "recent_development metadata is unavailable in schema v1 snapshots; "
            "refresh with scripts.github_api to produce schema v2."
        )

    login = data["login"]
    entries = data["recent_development"]["entries"]
    if not entries:
        return EMPTY_STATE

    lines: list[str] = []
    for entry in entries:
        name = entry["name"]
        date_str = entry["pushed_at"][:10]  # Canonical UTC YYYY-MM-DD
        lang = entry["primary_language"]
        url = f"https://github.com/{login}/{name}"
        label = _escape_md_label(name)
        if lang is not None:
            lang_label = _escape_md_label(lang)
            lines.append(f"- [{label}]({url}) \u00b7 {lang_label} \u00b7 {date_str}")
        else:
            lines.append(f"- [{label}]({url}) \u00b7 {date_str}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render the native Markdown Recent Development list from a schema v2 snapshot."
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to validated schema v2 normalized JSON snapshot.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Safe output path (e.g. .preview/recent-development.md). Protected repo files are refused.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    args = parser.parse_args(argv)

    repo_root = args.root.resolve()
    try:
        validate_output_path(args.output, repo_root)
        if args.output.is_symlink():
            raise DataValidationError("Refusing to write through a symlink.")
        if not args.input.is_file():
            raise FileNotFoundError(f"Snapshot file not found: {args.input.as_posix()}")
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        md = render_recent_development_markdown(payload)
        changed = atomic_write_if_changed(args.output, md.encode("utf-8"))
        status = "WROTE" if changed else "UNCHANGED"
        print(f"[{status}] {args.output.as_posix()} ({len(md.encode('utf-8'))} bytes)")
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
