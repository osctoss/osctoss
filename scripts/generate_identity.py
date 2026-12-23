"""Deterministic Phase 03 generator for the animated engineering identity panel SVG.

Loads owner identity from ``config/profile.json`` and grayscale tokens from
``config/theme.json``, embeds the offline subsetted JetBrains Mono 2.304 WOFF
fonts from ``assets/fonts/`` when present (SIL OFL 1.1), and writes a
self-contained 5-second left-to-right stepped character-reveal SVG to
``assets/generated/static/identity.svg``.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from scripts.validate import (
    ValidationReport,
    validate_identity,
    validate_profile,
    validate_theme,
)

ANIMATION_DURATION_SECONDS = Decimal("5")
CHAR_ADVANCE_EM = Decimal("0.60")  # JetBrains Mono exact advance ratio
CLIP_LEFT_PAD = 4
CLIP_SAFE_MAX_WIDTH = 408  # Panel 440px - 24px clip x - 8px right margin

IDENTITY_TITLE = "Manish Patel — Osctoss"
IDENTITY_DESC = (
    "Engineering identity panel for Manish Patel (Osctoss): "
    "Computer Science, AI and Software Engineering. Rather None Than One."
)

REDUCED_MOTION_CSS = (
    ".identity-static{display:none}"
    "@media (prefers-reduced-motion: reduce){"
    ".identity-animated{display:none}"
    ".identity-static{display:inline}}"
)


def _fmt_dec(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.quantize(Decimal("0.000001")), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _fmt_px(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.quantize(Decimal("0.01")), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _build_font_face_css(root: Path | None, theme: dict[str, Any]) -> str:
    """Embed local subsetted JetBrains Mono WOFF files as self-contained data URIs."""
    if root is None:
        return ""
    typo = theme.get("typography", {})
    subsets = typo.get("font_subsets", {})
    if not isinstance(subsets, dict) or not subsets:
        return ""

    rules: list[str] = []
    weight_map = (("regular", "400"), ("bold", "700"))
    for key, weight in weight_map:
        rel = subsets.get(key)
        if not rel:
            continue
        font_path = root / rel
        if not font_path.is_file():
            continue
        raw = font_path.read_bytes()
        mime = "font/woff2" if font_path.suffix.lower() == ".woff2" else "font/woff"
        fmt = "woff2" if mime == "font/woff2" else "woff"
        encoded = base64.b64encode(raw).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'JetBrains Mono';font-style:normal;"
            f"font-weight:{weight};font-display:block;"
            f"src:url(data:{mime};base64,{encoded}) format('{fmt}');}}"
        )
    return "".join(rules)


def _split_focus_lines(focus: str) -> tuple[str, ...]:
    """Split configured engineering focus cleanly into 2 balanced lines with middle-dot."""
    normalized = focus.strip()
    if normalized == "Computer Science, AI and Software Engineering":
        return ("Computer Science", "AI \u00b7 Software Engineering")
    if "," in normalized:
        left, right = normalized.split(",", 1)
        right_clean = right.strip().replace(" and ", " \u00b7 ")
        return (left.strip(), right_clean)
    return (normalized,)


def _build_line_specs(
    profile: dict[str, Any], theme: dict[str, Any]
) -> list[dict[str, Any]]:
    owner = profile["owner"]
    id_cfg = theme["identity"]
    sizes = id_cfg["font_sizes"]
    pad_x = int(id_cfg["padding_x_px"])
    primary_color = id_cfg["text_primary"]
    secondary_color = id_cfg["text_secondary"]

    focus_lines = _split_focus_lines(owner["focus"])

    specs: list[dict[str, Any]] = [
        {
            "id": "line-name",
            "text": owner["primary_name"],
            "x": pad_x,
            "y": 122,
            "font_size": int(sizes["primary_name_px"]),
            "font_weight": "700",
            "fill": primary_color,
            "start_s": Decimal("0.15"),
            "end_s": Decimal("1.15"),
        },
        {
            "id": "line-alias",
            "text": owner["secondary_name"],
            "x": pad_x,
            "y": 158,
            "font_size": int(sizes["secondary_name_px"]),
            "font_weight": "400",
            "fill": secondary_color,
            "start_s": Decimal("1.20"),
            "end_s": Decimal("1.80"),
        },
    ]

    if len(focus_lines) == 1:
        specs.append(
            {
                "id": "line-focus-1",
                "text": focus_lines[0],
                "x": pad_x,
                "y": 224,
                "font_size": int(sizes["focus_px"]),
                "font_weight": "400",
                "fill": secondary_color,
                "start_s": Decimal("1.85"),
                "end_s": Decimal("3.85"),
            }
        )
    else:
        specs.append(
            {
                "id": "line-focus-1",
                "text": focus_lines[0],
                "x": pad_x,
                "y": 212,
                "font_size": int(sizes["focus_px"]),
                "font_weight": "400",
                "fill": secondary_color,
                "start_s": Decimal("1.85"),
                "end_s": Decimal("2.80"),
            }
        )
        specs.append(
            {
                "id": "line-focus-2",
                "text": focus_lines[1],
                "x": pad_x,
                "y": 240,
                "font_size": int(sizes["focus_px"]),
                "font_weight": "400",
                "fill": secondary_color,
                "start_s": Decimal("2.85"),
                "end_s": Decimal("3.85"),
            }
        )

    specs.append(
        {
            "id": "line-tagline",
            "text": owner["tagline"],
            "x": pad_x,
            "y": 310,
            "font_size": int(sizes["tagline_px"]),
            "font_weight": "400",
            "fill": primary_color,
            "start_s": Decimal("3.90"),
            "end_s": Decimal("4.85"),
        }
    )
    return specs


def _build_discrete_typing_keyframes(
    text: str, font_size: int, start_s: Decimal, end_s: Decimal
) -> tuple[str, str]:
    """Return synchronized (values, keyTimes) for left-to-right stepped glyph reveal."""
    char_count = max(1, len(text))
    step_s = (end_s - start_s) / char_count
    char_w = Decimal(font_size) * CHAR_ADVANCE_EM

    values: list[str] = ["0"]
    times: list[str] = ["0"]

    for idx in range(1, char_count + 1):
        t = start_s + step_s * (idx - 1)
        w = min(Decimal(CLIP_SAFE_MAX_WIDTH), Decimal(CLIP_LEFT_PAD) + char_w * idx)
        values.append(_fmt_px(w))
        times.append(_fmt_dec(t / ANIMATION_DURATION_SECONDS))

    final_w = _fmt_px(Decimal(CLIP_SAFE_MAX_WIDTH))
    values.append(final_w)
    times.append(_fmt_dec(end_s / ANIMATION_DURATION_SECONDS))
    values.append(final_w)
    times.append("1")

    return ";".join(values), ";".join(times)


def build_identity_svg(
    profile: dict[str, Any], theme: dict[str, Any], *, root: Path | None = None
) -> bytes:
    """Build deterministic self-contained animated identity SVG bytes."""
    id_cfg = theme["identity"]
    width = int(id_cfg["width_px"])
    height = int(id_cfg["height_px"])
    pad_x = int(id_cfg["padding_x_px"])
    bg = id_cfg["background"]
    divider = id_cfg["divider"]
    font_stack = theme["typography"]["fallback_stack"]
    dur_str = f"{_fmt_px(ANIMATION_DURATION_SECONDS)}s"
    font_css = _build_font_face_css(root, theme)

    specs = _build_line_specs(profile, theme)

    clip_defs: list[str] = []
    text_defs: list[str] = []
    animated_uses: list[str] = []
    static_uses: list[str] = []

    for spec in specs:
        line_id = spec["id"]
        clip_id = f"clip-{line_id}"
        font_size = spec["font_size"]
        baseline_y = spec["y"]
        clip_x = spec["x"] - CLIP_LEFT_PAD
        clip_y = baseline_y - int(font_size * 1.05)
        clip_h = int(font_size * 1.45)

        values, key_times = _build_discrete_typing_keyframes(
            spec["text"], font_size, spec["start_s"], spec["end_s"]
        )

        clip_defs.append(
            f'<clipPath id="{clip_id}" clipPathUnits="userSpaceOnUse">'
            f'<rect x="{clip_x}" y="{clip_y}" width="{CLIP_SAFE_MAX_WIDTH}" height="{clip_h}">'
            f'<animate attributeName="width" begin="0s" dur="{dur_str}" '
            f'values="{values}" keyTimes="{key_times}" '
            f'calcMode="discrete" repeatCount="1" fill="freeze"/>'
            f"</rect></clipPath>"
        )

        text_defs.append(
            f'<text id="{line_id}" x="{spec["x"]}" y="{baseline_y}" '
            f'fill={quoteattr(spec["fill"])} font-family={quoteattr(font_stack)} '
            f'font-size="{font_size}" font-weight={quoteattr(spec["font_weight"])}>'
            f"{escape(spec['text'])}</text>"
        )

        animated_uses.append(f'<use href="#{line_id}" clip-path="url(#{clip_id})"/>')
        static_uses.append(f'<use href="#{line_id}"/>')

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="identity-title identity-desc">',
        f'<title id="identity-title">{escape(IDENTITY_TITLE)}</title>',
        f'<desc id="identity-desc">{escape(IDENTITY_DESC)}</desc>',
        f"<style>{font_css}{REDUCED_MOTION_CSS}</style>",
        f"<defs>{''.join(clip_defs)}{''.join(text_defs)}</defs>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill={quoteattr(bg)}/>',
        f'<line x1="{pad_x}" y1="274" x2="{width - pad_x}" y2="274" stroke={quoteattr(divider)} stroke-width="1"/>',
        f'<g class="identity-animated">{"".join(animated_uses)}</g>',
        f'<g class="identity-static">{"".join(static_uses)}</g>',
        "</svg>",
    ]
    return "".join(parts).encode("utf-8")


def _atomic_write_if_changed(output_path: Path, content: bytes) -> bool:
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


def generate_identity(root: Path, output_path: Path) -> tuple[bool, bytes]:
    config_dir = root / "config"
    report = ValidationReport()
    profile = validate_profile(config_dir / "profile.json", report)
    theme = validate_theme(config_dir / "theme.json", report)
    if not report.ok or profile is None or theme is None:
        raise ValueError("Configuration validation failed:\n- " + "\n- ".join(report.errors))

    generated_bytes = build_identity_svg(profile, theme, root=root)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".identity-validate.", suffix=".svg", dir=str(output_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(generated_bytes)
        id_report = ValidationReport()
        validate_identity(tmp_path, profile, id_report, strict_assets=True)
        if not id_report.ok:
            raise ValueError(
                "Generated identity SVG failed validation:\n- "
                + "\n- ".join(id_report.errors)
            )
    finally:
        tmp_path.unlink(missing_ok=True)

    changed = _atomic_write_if_changed(output_path, generated_bytes)
    return changed, generated_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the deterministic animated engineering identity panel SVG."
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
        help="Optional explicit output path (defaults to <root>/assets/generated/static/identity.svg).",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    output_path = (
        args.output.resolve()
        if args.output is not None
        else root / "assets" / "generated" / "static" / "identity.svg"
    )

    try:
        changed, content = generate_identity(root, output_path)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    sha256 = hashlib.sha256(content).hexdigest()
    status = "WROTE" if changed else "UNCHANGED"
    print(f"[{status}] {output_path.as_posix()} ({len(content)} bytes, sha256={sha256})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
