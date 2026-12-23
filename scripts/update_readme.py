"""Deterministic bounded-marker updater for README.md Recent Public Development.

Replaces strictly the bytes between the unique standalone ASCII markers:
  <!-- RECENT_DEVELOPMENT:START -->
  <!-- RECENT_DEVELOPMENT:END -->

Preserves all bytes outside that region verbatim, including line endings,
and validates that the generated body matches the canonical schema v2 output
of ``scripts.generate_recent.render_recent_development_markdown``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from scripts.generate_recent import render_recent_development_markdown
from scripts.github_data import DataValidationError

START_MARKER = "<!-- RECENT_DEVELOPMENT:START -->"
END_MARKER = "<!-- RECENT_DEVELOPMENT:END -->"


class MarkerError(ValueError):
    """Raised when README markers are missing, duplicated, malformed, or out of order."""


def _assert_safe_body(body_lf: str) -> None:
    if START_MARKER in body_lf or END_MARKER in body_lf:
        raise MarkerError("Generated body must not contain marker tokens.")
    if not body_lf.endswith("\n"):
        raise MarkerError("Generated body must end with a newline.")
    if any(ch in body_lf for ch in ("\r", "\x00")):
        raise MarkerError("Generated body contains invalid control characters.")


def split_readme_markers(raw_bytes: bytes) -> tuple[bytes, bytes, bytes, bytes]:
    """Split README raw bytes into (prefix_incl_start, body, suffix_incl_end, eol).

    Requires exactly one standalone start marker line and one standalone end
    marker line in order. Works identically for LF and CRLF line endings without
    altering any bytes outside the bounded region.
    """
    try:
        raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MarkerError("README.md is not valid UTF-8.") from exc

    lines = raw_bytes.splitlines(keepends=True)
    start_indices: list[int] = []
    end_indices: list[int] = []

    for idx, line_bytes in enumerate(lines):
        stripped = line_bytes.rstrip(b"\r\n").decode("utf-8")
        if stripped == START_MARKER:
            start_indices.append(idx)
        elif stripped == END_MARKER:
            end_indices.append(idx)
        elif START_MARKER in stripped or END_MARKER in stripped:
            raise MarkerError(f"Malformed midline marker on line {idx + 1}.")

    if len(start_indices) != 1 or len(end_indices) != 1:
        raise MarkerError(
            f"Expected exactly 1 start and 1 end marker, found "
            f"{len(start_indices)} start and {len(end_indices)} end."
        )
    s_idx = start_indices[0]
    e_idx = end_indices[0]
    if s_idx >= e_idx:
        raise MarkerError("Start marker must appear before end marker.")

    start_line = lines[s_idx]
    if start_line.endswith(b"\r\n"):
        eol = b"\r\n"
    elif start_line.endswith(b"\n"):
        eol = b"\n"
    else:
        raise MarkerError("Start marker line must be terminated by a newline.")

    prefix = b"".join(lines[: s_idx + 1])
    body = b"".join(lines[s_idx + 1 : e_idx])
    suffix = b"".join(lines[e_idx:])
    return prefix, body, suffix, eol


def replace_recent_block(raw_bytes: bytes, expected_body_lf: str) -> bytes:
    """Return new README bytes with ONLY the bounded marker body replaced."""
    _assert_safe_body(expected_body_lf)
    prefix, _old_body, suffix, eol = split_readme_markers(raw_bytes)
    new_body = expected_body_lf.encode("utf-8")
    if eol == b"\r\n":
        new_body = new_body.replace(b"\n", b"\r\n")
    return prefix + new_body + suffix


def verify_readme_bounded_change(
    baseline_bytes: bytes, candidate_bytes: bytes, expected_body_lf: str
) -> None:
    """Raise MarkerError if candidate differs from baseline anywhere outside expected block."""
    expected_candidate = replace_recent_block(baseline_bytes, expected_body_lf)
    if candidate_bytes != expected_candidate:
        # Diagnose whether outside-marker bytes changed vs wrong body.
        base_prefix, _bb, base_suffix, _beol = split_readme_markers(baseline_bytes)
        cand_prefix, _cb, cand_suffix, _ceol = split_readme_markers(candidate_bytes)
        if cand_prefix != base_prefix or cand_suffix != base_suffix:
            raise MarkerError("README.md modified outside RECENT_DEVELOPMENT markers.")
        raise MarkerError("README.md RECENT_DEVELOPMENT body does not match canonical snapshot output.")


def update_readme_file(readme_path: Path, snapshot_path: Path) -> bool:
    """Atomically update README.md bounded block from validated v2 snapshot. Returns True if changed."""
    if readme_path.is_symlink() or not readme_path.is_file():
        raise MarkerError(f"Target README must be a regular file: {readme_path.as_posix()}")
    if not snapshot_path.is_file():
        raise FileNotFoundError(f"Snapshot file not found: {snapshot_path.as_posix()}")

    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    expected_body = render_recent_development_markdown(payload)
    baseline = readme_path.read_bytes()
    candidate = replace_recent_block(baseline, expected_body)

    if candidate == baseline:
        return False

    fd, tmp_name = tempfile.mkstemp(prefix=".README.", suffix=".tmp", dir=str(readme_path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(candidate)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, readme_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Update ONLY the bounded RECENT_DEVELOPMENT block inside README.md from a schema v2 snapshot."
    )
    parser.add_argument("--input", type=Path, required=True, help="Path to validated schema v2 snapshot.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root containing README.md.",
    )
    args = parser.parse_args(argv)

    readme_path = args.root.resolve() / "README.md"
    try:
        changed = update_readme_file(readme_path, args.input)
        status = "WROTE" if changed else "UNCHANGED"
        print(f"[{status}] {readme_path.as_posix()}")
        return 0
    except (MarkerError, DataValidationError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
