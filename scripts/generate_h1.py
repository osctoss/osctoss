"""Deterministic Phase H1 generator for static profile enhancement SVGs.

Generates:
  - ``assets/generated/static/engineering-philosophy.svg`` (5-step vertical flow + subtle 1.8s reveal)
  - ``assets/generated/static/profile-architecture.svg`` (5-stage self-generating architecture)
  - ``assets/generated/static/badges/<slug>.svg`` (15 monochrome icon-and-label badges, height 34px)

Vendors only minimal 24x24 Simple Icons v16.41.0 (CC0-1.0) path geometry from
``config/badge_icons.json`` with automatic text-only fallback if an icon is missing.
Pure Python standard library; zero network calls, zero third-party dependencies,
zero modification to existing hero/dynamic SVGs, README, or workflows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

FONT_STACK = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

BG_CHARCOAL = "#181818"
SURFACE = "#1E1E1E"
BORDER = "#30363D"
ACCENT = "#5A5A5A"
TEXT_PRIMARY = "#E8E8E8"
TEXT_SECONDARY = "#C4C4C4"
TEXT_MUTED = "#909090"
ICON_COLOR = "#E8E8E8"

PHILOSOPHY_STEPS: tuple[tuple[str, str, float, float], ...] = (
    ("Problem", "Understand requirements and constraints", 0.05, 0.35),
    ("System", "Identify components and relationships", 0.30, 0.60),
    ("Architecture", "Design interactions and boundaries", 0.55, 0.85),
    ("Implementation", "Build, integrate and optimize", 0.80, 1.10),
    ("Evaluation", "Measure, validate and refine", 1.05, 1.35),
)
PHILOSOPHY_DURATION = 1.8
FEEDBACK_START = 1.30
FEEDBACK_END = 1.75

ARCH_STAGES: tuple[tuple[str, str, str, str], ...] = (
    ("GitHub", "Actions", "Daily schedule", "or manual run"),
    ("GitHub", "GraphQL API", "Read-only", "data fetch"),
    ("Python", "Processing", "Normalize &", "validate"),
    ("Custom SVG", "Generator", "Deterministic", "rendering"),
    ("GitHub", "README", "Validated", "asset publish"),
)

REDUCED_MOTION_CSS = (
    ".h1-static{display:none}"
    "@media (prefers-reduced-motion: reduce){"
    ".h1-animated{display:none}"
    ".h1-static{display:inline}}"
)


def _fmt_kt(seconds: float, duration: float = PHILOSOPHY_DURATION) -> str:
    val = seconds / duration
    if val <= 0:
        return "0"
    if val >= 1:
        return "1"
    return f"{val:.4f}".rstrip("0").rstrip(".")


def _load_badge_icons(root: Path) -> dict[str, str]:
    icons_path = root / "config" / "badge_icons.json"
    if not icons_path.is_file():
        return {}
    data = json.loads(icons_path.read_text(encoding="utf-8"))
    icons = data.get("icons", {})
    if not isinstance(icons, dict):
        return {}
    return {
        slug: entry["d"]
        for slug, entry in icons.items()
        if isinstance(entry, dict) and isinstance(entry.get("d"), str) and entry["d"].strip()
    }


def render_engineering_philosophy_svg() -> bytes:
    """Render 5-step vertical Engineering Philosophy diagram without redundant heading."""
    width = 760
    height = 380
    box_x = 28
    box_w = 610
    box_h = 46
    start_y = 26
    step_gap = 64

    stage_defs: list[str] = []
    anim_uses: list[str] = []
    static_uses: list[str] = []

    for idx, (label, desc, t_start, t_end) in enumerate(PHILOSOPHY_STEPS):
        y = start_y + idx * step_gap
        cy = y + box_h // 2
        gid = f"phil-step-{idx + 1}"
        num = f"0{idx + 1}"

        connector = ""
        if idx < len(PHILOSOPHY_STEPS) - 1:
            ay1 = y + box_h
            ay2 = y + step_gap
            ax = box_x + 42
            connector = (
                f'<line x1="{ax}" y1="{ay1}" x2="{ax}" y2="{ay2 - 4}" stroke="{ACCENT}" stroke-width="1.3"/>'
                f'<polygon points="{ax - 4},{ay2 - 6} {ax + 4},{ay2 - 6} {ax},{ay2}" fill="{TEXT_SECONDARY}"/>'
            )

        stage_defs.append(
            f'<g id="{gid}">'
            f'<rect x="{box_x}" y="{y}" width="{box_w}" height="{box_h}" rx="4" '
            f'fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>'
            f'<text x="{box_x + 18}" y="{cy + 4}" fill="{TEXT_MUTED}" font-size="11">{num}</text>'
            f'<text x="{box_x + 52}" y="{cy + 4}" fill="{TEXT_PRIMARY}" font-size="13" font-weight="700">'
            f'{escape(label)}</text>'
            f'<text x="{box_x + 206}" y="{cy + 4}" fill="{TEXT_SECONDARY}" font-size="12.5">'
            f'{escape(desc)}</text>'
            f"{connector}"
            f"</g>"
        )

        kt = f"0;{_fmt_kt(t_start)};{_fmt_kt(t_end)};1"
        anim_uses.append(
            f'<use href="#{gid}" opacity="1">'
            f'<animate attributeName="opacity" begin="0s" dur="{PHILOSOPHY_DURATION:g}s" '
            f'values="0;0;1;1" keyTimes="{kt}" repeatCount="1" fill="freeze"/>'
            f"</use>"
        )
        static_uses.append(f'<use href="#{gid}"/>')

    y_top_mid = start_y + box_h // 2
    y_bot_mid = start_y + 4 * step_gap + box_h // 2
    x_right = box_x + box_w
    x_loop = 696
    mid_y = (y_top_mid + y_bot_mid) // 2
    fb_def = (
        f'<g id="phil-feedback">'
        f'<path d="M{x_right} {y_bot_mid} H{x_loop} V{y_top_mid} H{x_right + 8}" '
        f'fill="none" stroke="{TEXT_MUTED}" stroke-width="1.3" stroke-dasharray="4 3"/>'
        f'<polygon points="{x_right + 8},{y_top_mid - 4} {x_right + 8},{y_top_mid + 4} {x_right},{y_top_mid}" '
        f'fill="{TEXT_SECONDARY}"/>'
        f'<text x="{x_loop + 18}" y="{mid_y}" fill="{TEXT_SECONDARY}" font-size="11" '
        f'text-anchor="middle" transform="rotate(90 {x_loop + 18} {mid_y})">'
        f'continuous evaluation</text>'
        f"</g>"
    )
    fb_kt = f"0;{_fmt_kt(FEEDBACK_START)};{_fmt_kt(FEEDBACK_END)};1"
    anim_uses.append(
        f'<use href="#phil-feedback" opacity="1">'
        f'<animate attributeName="opacity" begin="0s" dur="{PHILOSOPHY_DURATION:g}s" '
        f'values="0;0;1;1" keyTimes="{fb_kt}" repeatCount="1" fill="freeze"/>'
        f"</use>"
    )
    static_uses.append('<use href="#phil-feedback"/>')

    title = "Engineering Philosophy — Problem to Evaluation Feedback Loop"
    desc = (
        "Five-step vertical systems approach: Problem, System, Architecture, "
        "Implementation, and Evaluation, with a feedback loop back to Problem."
    )
    doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="phil-title phil-desc">'
        f'<title id="phil-title">{escape(title)}</title>'
        f'<desc id="phil-desc">{escape(desc)}</desc>'
        f"<style>text{{font-family:{FONT_STACK};}}{REDUCED_MOTION_CSS}</style>"
        f'<defs>{"".join(stage_defs)}{fb_def}</defs>'
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{BG_CHARCOAL}"/>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" fill="none" stroke="{BORDER}" stroke-width="1"/>'
        f'<g class="h1-animated">{"".join(anim_uses)}</g>'
        f'<g class="h1-static">{"".join(static_uses)}</g>'
        f'<text x="28" y="356" fill="{TEXT_SECONDARY}" font-size="11">'
        f'Iterative flow: evaluation insights inform the next cycle of problem framing and architecture.</text>'
        f"</svg>"
    )
    return doc.encode("utf-8")


def render_profile_architecture_svg() -> bytes:
    """Render compact static 5-stage pipeline diagram without redundant heading."""
    width = 760
    height = 176
    box_w = 128
    box_h = 98
    gap = 16
    start_x = 28
    y = 26

    parts: list[str] = []
    for idx, (t1, t2, d1, d2) in enumerate(ARCH_STAGES):
        x = start_x + idx * (box_w + gap)
        cx = x + box_w // 2
        parts.append(
            f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="4" '
            f'fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>'
            f'<text x="{cx}" y="{y + 20}" fill="{TEXT_MUTED}" font-size="10.5" text-anchor="middle">0{idx + 1}</text>'
            f'<text x="{cx}" y="{y + 39}" fill="{TEXT_PRIMARY}" font-size="12" font-weight="700" text-anchor="middle">{escape(t1)}</text>'
            f'<text x="{cx}" y="{y + 54}" fill="{TEXT_PRIMARY}" font-size="12" font-weight="700" text-anchor="middle">{escape(t2)}</text>'
            f'<text x="{cx}" y="{y + 74}" fill="{TEXT_SECONDARY}" font-size="10" text-anchor="middle">{escape(d1)}</text>'
            f'<text x="{cx}" y="{y + 86}" fill="{TEXT_SECONDARY}" font-size="10" text-anchor="middle">{escape(d2)}</text>'
        )
        if idx < len(ARCH_STAGES) - 1:
            ax1 = x + box_w
            ax2 = ax1 + gap
            ay = y + box_h // 2
            parts.append(
                f'<line x1="{ax1}" y1="{ay}" x2="{ax2 - 4}" y2="{ay}" stroke="{ACCENT}" stroke-width="1.4"/>'
                f'<polygon points="{ax2 - 5},{ay - 4} {ax2 - 5},{ay + 4} {ax2},{ay}" fill="{TEXT_SECONDARY}"/>'
            )

    parts.append(f'<line x1="28" y1="142" x2="732" y2="142" stroke="{BORDER}" stroke-width="1"/>')
    parts.append(
        f'<text x="28" y="160" fill="{TEXT_SECONDARY}" font-size="10.5">'
        f'Gated bot commits update only dynamic SVGs and the Recent Public Development block; other prose stays human-controlled.</text>'
    )

    title = "How This Profile Works — Self-Generating Architecture"
    desc = (
        "Five-stage pipeline: GitHub Actions triggers scheduled execution, retrieves data via "
        "GitHub GraphQL API, normalizes and validates in Python, renders deterministic SVGs, "
        "and publishes only validated dynamic assets referenced by the GitHub README."
    )
    doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="arch-title arch-desc">'
        f'<title id="arch-title">{escape(title)}</title>'
        f'<desc id="arch-desc">{escape(desc)}</desc>'
        f"<style>text{{font-family:{FONT_STACK};}}</style>"
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{BG_CHARCOAL}"/>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" fill="none" stroke="{BORDER}" stroke-width="1"/>'
        f'{"".join(parts)}'
        f"</svg>"
    )
    return doc.encode("utf-8")


def render_badge_svg(name: str, icon_d: str | None = None) -> bytes:
    """Render a compact 34px monochrome icon-and-label badge (text-only fallback if icon_d is None)."""
    height = 34
    font_size = 12
    text_w = max(24, round(len(name) * 7.4))
    pad_x = 12

    if icon_d:
        icon_size = 18
        icon_gap = 8
        width = pad_x + icon_size + icon_gap + text_w + pad_x
        scale = icon_size / 24.0
        icon_y = (height - icon_size) / 2
        text_x = pad_x + icon_size + icon_gap
        icon_markup = (
            f'<g transform="translate({pad_x} {icon_y:g}) scale({scale:.4f})">'
            f'<path fill="{ICON_COLOR}" d={quoteattr(icon_d)}/>'
            f"</g>"
        )
        text_anchor = "start"
    else:
        width = pad_x + text_w + pad_x
        text_x = width / 2
        icon_markup = ""
        text_anchor = "middle"

    doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label={quoteattr(name)}>'
        f"<title>{escape(name)}</title>"
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="5" '
        f'fill="{BG_CHARCOAL}" stroke="{BORDER}" stroke-width="1"/>'
        f"{icon_markup}"
        f'<text x="{text_x:g}" y="21" fill="{TEXT_PRIMARY}" '
        f'font-family={quoteattr(FONT_STACK)} font-size="{font_size}" font-weight="600" '
        f'text-anchor="{text_anchor}">{escape(name)}</text>'
        f"</svg>"
    )
    return doc.encode("utf-8")


def _write_if_changed(path: Path, content: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == content:
        return "UNCHANGED"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return "WROTE"


def generate_h1_assets(root: Path, output_dir: Path | None = None) -> dict[str, tuple[str, int, str]]:
    """Generate philosophy diagram, architecture diagram, and all 15 badges deterministically."""
    stack_path = root / "config" / "stack.json"
    stack = json.loads(stack_path.read_text(encoding="utf-8"))
    icons = _load_badge_icons(root)
    out_base = output_dir if output_dir is not None else root / "assets" / "generated" / "static"
    badges_dir = out_base / "badges"

    outputs: dict[Path, bytes] = {
        out_base / "engineering-philosophy.svg": render_engineering_philosophy_svg(),
        out_base / "profile-architecture.svg": render_profile_architecture_svg(),
    }

    badge_count = 0
    for group in stack["groups"]:
        for tech in group["technologies"]:
            slug = tech["slug"]
            name = tech["name"]
            outputs[badges_dir / f"{slug}.svg"] = render_badge_svg(name, icons.get(slug))
            badge_count += 1
    if badge_count != 15:
        raise ValueError(f"Expected exactly 15 stack badges, got {badge_count}.")

    results: dict[str, tuple[str, int, str]] = {}
    for target, content in outputs.items():
        status = _write_if_changed(target, content)
        rel = target.relative_to(out_base).as_posix()
        results[rel] = (status, len(content), hashlib.sha256(content).hexdigest())
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate Phase H1 static profile enhancement SVGs and 15 technology badges."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Optional output directory (defaults to <root>/assets/generated/static).",
    )
    args = parser.parse_args(argv)

    try:
        results = generate_h1_assets(
            args.root.resolve(), args.output_dir.resolve() if args.output_dir else None
        )
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    total = 0
    for rel, (status, size, sha) in sorted(results.items()):
        total += size
        print(f"[{status}] {rel} ({size} bytes, sha256={sha})")
    print(f"[TOTAL_H1] {len(results)} files, {total} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
