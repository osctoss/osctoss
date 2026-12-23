"""Deterministic Phase 02 generator for the terminal-style vector portrait SVG.

Reads the immutable canonical source ``assets/source/portrait.svg``, validates it
strictly, and writes a self-contained SMIL-animated SVG using a 5-second, 64-row
right-to-left top-to-bottom mask reveal, static fallback, and
``prefers-reduced-motion: reduce`` support to
``assets/generated/static/portrait-animated.svg``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from scripts.validate import (
    EXPECTED_PORTRAIT,
    ValidationReport,
    validate_animated_portrait,
    validate_portrait,
)

ANIMATION_DURATION_SECONDS = Decimal("5")
ROW_COUNT = 64
ROW_DURATION_SECONDS = ANIMATION_DURATION_SECONDS / ROW_COUNT  # Exact: 0.078125s

TONAL_LAYERS: tuple[tuple[str, str], ...] = (
    ("portrait-shadow", "#505050"),
    ("portrait-midtone", "#A0A0A0"),
    ("portrait-highlight", "#E8E8E8"),
)

PORTRAIT_TITLE = "Manish Patel — monochrome vector portrait"
PORTRAIT_DESC = (
    "Four-tone vector portrait of Manish Patel on a charcoal background "
    "with a five-second terminal-style right-to-left row reveal."
)

REDUCED_MOTION_CSS = (
    ".portrait-static{display:none}"
    "@media (prefers-reduced-motion: reduce){"
    ".portrait-animated{display:none}"
    ".portrait-static{display:inline}}"
)


def _fmt_dec(value: Decimal) -> str:
    """Format an exact terminating Decimal compactly without scientific notation."""
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def build_animated_portrait_svg(source_bytes: bytes) -> bytes:
    """Build deterministic 5-second, 64-row right-to-left terminal mask SVG bytes."""
    root = ET.fromstring(source_bytes)
    width = root.attrib["width"]
    height = root.attrib["height"]
    view_box = root.attrib["viewBox"]
    h_dec = Decimal(height)
    row_height = h_dec / ROW_COUNT  # Exact: 1402 / 64 = 21.90625
    children = list(root)

    base_path = children[0]
    base_fill = base_path.attrib["fill"]
    base_d = base_path.attrib["d"]

    tone_defs: list[str] = []
    use_refs: list[str] = []

    for idx, (layer_id, expected_fill) in enumerate(TONAL_LAYERS, start=1):
        path_el = children[idx]
        fill = path_el.attrib["fill"]
        if fill.upper() != expected_fill:
            raise ValueError(
                f"Expected tone layer {idx} fill {expected_fill}, got {fill}."
            )
        fill_rule = path_el.attrib["fill-rule"]
        d_value = path_el.attrib["d"]

        tone_defs.append(
            f"<path id={quoteattr(layer_id)} fill={quoteattr(fill)} "
            f"fill-rule={quoteattr(fill_rule)} d={quoteattr(d_value)}/>"
        )
        use_refs.append(f'<use href="#{layer_id}"/>')

    row_boundaries = ";".join(_fmt_dec(row_height * i) for i in range(ROW_COUNT + 1))
    key_times = ";".join(_fmt_dec(Decimal(i) / ROW_COUNT) for i in range(ROW_COUNT + 1))
    dur_str = f"{_fmt_dec(ANIMATION_DURATION_SECONDS)}s"
    row_dur_str = f"{_fmt_dec(ROW_DURATION_SECONDS)}s"
    row_h_str = _fmt_dec(row_height)

    mask_def = (
        f'<mask id="reveal-mask" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" '
        f'x="0" y="0" width={quoteattr(width)} height={quoteattr(height)}>'
        f'<rect id="reveal-done" x="0" y="0" width={quoteattr(width)} height={quoteattr(height)} fill="#fff">'
        f'<animate attributeName="height" begin="0s" dur="{dur_str}" '
        f'values="{row_boundaries}" keyTimes="{key_times}" '
        f'calcMode="discrete" repeatCount="1" fill="freeze"/>'
        f"</rect>"
        f'<rect id="reveal-active" x="0" y={quoteattr(height)} width={quoteattr(width)} '
        f'height="{row_h_str}" fill="#fff">'
        f'<animate attributeName="y" begin="0s" dur="{dur_str}" '
        f'values="{row_boundaries}" keyTimes="{key_times}" '
        f'calcMode="discrete" repeatCount="1" fill="freeze"/>'
        f'<animate attributeName="x" begin="0s" dur="{row_dur_str}" '
        f'from={quoteattr(width)} to="0" repeatCount="{ROW_COUNT}" fill="freeze"/>'
        f"</rect>"
        f"</mask>"
    )

    uses_markup = "".join(use_refs)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width={quoteattr(width)} '
        f'height={quoteattr(height)} viewBox={quoteattr(view_box)} '
        f'role="img" aria-labelledby="portrait-title portrait-desc">',
        f'<title id="portrait-title">{escape(PORTRAIT_TITLE)}</title>',
        f'<desc id="portrait-desc">{escape(PORTRAIT_DESC)}</desc>',
        f"<style>{REDUCED_MOTION_CSS}</style>",
        f"<defs>{mask_def}{''.join(tone_defs)}</defs>",
        f"<path fill={quoteattr(base_fill)} d={quoteattr(base_d)}/>",
        f'<g class="portrait-animated" mask="url(#reveal-mask)">{uses_markup}</g>',
        f'<g class="portrait-static">{uses_markup}</g>',
        "</svg>",
    ]
    return "".join(parts).encode("utf-8")


def _atomic_write_if_changed(output_path: Path, content: bytes) -> bool:
    """Write bytes atomically only when absent or changed. Returns True if written."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.is_file() and output_path.read_bytes() == content:
        return False

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        dir=str(output_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return True


def generate_portrait(
    source_path: Path,
    output_path: Path,
) -> tuple[bool, bytes]:
    """Validate source, generate animated SVG in memory, validate output, and write safely."""
    source_report = ValidationReport()
    validate_portrait(source_path, source_report, strict_assets=True)
    if not source_report.ok:
        raise ValueError("Source portrait validation failed:\n- " + "\n- ".join(source_report.errors))

    source_bytes = source_path.read_bytes()
    source_hash_before = hashlib.sha256(source_bytes).hexdigest()

    if output_path.resolve() == source_path.resolve():
        raise ValueError("Output path must not overwrite the immutable source portrait.")

    generated_bytes = build_animated_portrait_svg(source_bytes)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".portrait-validate.", suffix=".svg", dir=str(output_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(generated_bytes)
        anim_report = ValidationReport()
        validate_animated_portrait(tmp_path, source_path, anim_report, strict_assets=True)
        if not anim_report.ok:
            raise ValueError(
                "Generated animated portrait failed validation:\n- "
                + "\n- ".join(anim_report.errors)
            )
    finally:
        tmp_path.unlink(missing_ok=True)

    changed = _atomic_write_if_changed(output_path, generated_bytes)

    source_hash_after = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if source_hash_after != source_hash_before:
        raise RuntimeError("Source portrait changed unexpectedly during generation.")

    return changed, generated_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the deterministic SMIL-animated portrait SVG from assets/source/portrait.svg."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional explicit output path (defaults to <root>/assets/generated/static/portrait-animated.svg).",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    source_path = root / "assets" / "source" / "portrait.svg"
    output_path = (
        args.output.resolve()
        if args.output is not None
        else root / "assets" / "generated" / "static" / "portrait-animated.svg"
    )

    try:
        changed, content = generate_portrait(source_path, output_path)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    sha256 = hashlib.sha256(content).hexdigest()
    source_size = source_path.stat().st_size
    overhead = len(content) - source_size
    status = "WROTE" if changed else "UNCHANGED"
    print(
        f"[{status}] {output_path.as_posix()} "
        f"({len(content)} bytes, +{overhead} bytes vs {EXPECTED_PORTRAIT['bytes']} source, sha256={sha256})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
