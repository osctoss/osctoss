"""Deterministic Phase 05 renderer for the three dynamic GitHub profile SVGs.

Consumes a validated Phase 04 normalized JSON snapshot (no network calls, no
hardcoded owner metrics, no volatile generation timestamps) and writes:
  - ``stats.svg``
  - ``contributions.svg``
  - ``languages.svg``

All three outputs are rendered and strictly validated in a temporary staging
directory before replacing the target files, preserving last-known-good outputs
if any error occurs.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from scripts.github_data import (
    DataValidationError,
    compute_active_days,
    validate_normalized_data,
)
from scripts.validate import ValidationReport, validate_dynamic_svg

FONT_FAMILY = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

# Fixed monochrome palette matching the approved Phase 02/03 hero.
BG_CHARCOAL = "#181818"
BORDER_SUBTLE = "#30363D"
TRACK_BG = "#262626"
TEXT_PRIMARY = "#E8E8E8"
TEXT_SECONDARY = "#A0A0A0"
TEXT_MUTED = "#737373"

# Fixed ASCII intensity bins (stable across refreshes; zero clearly legible on #181818).
INTENSITY_BINS: tuple[tuple[int, int | None, str, str, str], ...] = (
    (0, 0, "\u00b7", "#707070", "0"),
    (1, 2, ":", "#8C8C8C", "1-2"),
    (3, 5, "+", "#A8A8A8", "3-5"),
    (6, 9, "*", "#C8C8C8", "6-9"),
    (10, None, "#", "#E8E8E8", "10+"),
)

LANGUAGE_BAR_COLORS = (
    "#E8E8E8",
    "#D0D0D0",
    "#B8B8B8",
    "#A0A0A0",
    "#8C8C8C",
    "#787878",
    "#666666",
    "#585858",
)

MONTH_ABBR = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TOP_LANGUAGES = 8
DYNAMIC_FILES = ("stats.svg", "contributions.svg", "languages.svg")


def _load_font_css(root: Path | None) -> str:
    if root is None:
        return ""
    fonts_dir = root / "assets" / "fonts"
    rules: list[str] = []
    for filename, weight in (
        ("JetBrainsMono-Regular-dynamic.woff", "400"),
        ("JetBrainsMono-Bold-dynamic.woff", "700"),
    ):
        path = fonts_dir / filename
        if not path.is_file():
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'JetBrains Mono';font-style:normal;"
            f"font-weight:{weight};font-display:block;"
            f"src:url(data:font/woff;base64,{encoded}) format('woff');}}"
        )
    return "".join(rules)


def _format_bytes_decimal(num_bytes: int) -> str:
    if num_bytes < 1000:
        return f"{num_bytes} B"
    if num_bytes < 1_000_000:
        return f"{num_bytes / 1000:.1f} kB"
    return f"{num_bytes / 1_000_000:.1f} MB"


def _classify_intensity(count: int) -> tuple[str, str]:
    for low, high, symbol, color, _label in INTENSITY_BINS:
        if high is None:
            if count >= low:
                return symbol, color
        elif low <= count <= high:
            return symbol, color
    return INTENSITY_BINS[0][2], INTENSITY_BINS[0][3]


def _svg_wrapper(
    *,
    width: int,
    height: int,
    title_id: str,
    title: str,
    desc_id: str,
    desc: str,
    font_css: str,
    body: str,
) -> bytes:
    style = f"<style>{font_css}text{{font-family:{FONT_FAMILY};}}</style>"
    doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="{title_id} {desc_id}">'
        f'<title id="{title_id}">{escape(title)}</title>'
        f'<desc id="{desc_id}">{escape(desc)}</desc>'
        f"{style}"
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{BG_CHARCOAL}"/>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" fill="none" stroke="{BORDER_SUBTLE}" stroke-width="1"/>'
        f"{body}"
        f"</svg>"
    )
    return doc.encode("utf-8")


def render_stats_svg(data: dict[str, Any], *, font_css: str = "") -> bytes:
    cw = data["contribution_window"]
    rs = data["repository_scope"]
    contrib_total = cw["contribution_total"]
    repo_count = rs["repository_count"]
    active_days = compute_active_days(cw)

    title = f"GitHub stats summary for {data['login']}"
    desc = (
        f"{contrib_total} GitHub-reported contributions and {active_days} active days "
        f"over the last 365 completed UTC days ({cw['from_date']} to {cw['through_date']}); "
        f"{repo_count} owned public non-fork repositories (profile excluded, archived included)."
    )

    cols = (
        (28, str(contrib_total), "Contributions", "Last 365 completed UTC days"),
        (281, str(repo_count), "Public repos", "Owned, non-fork; profile excl."),
        (535, str(active_days), "Active days", "Last 365 completed UTC days"),
    )
    parts: list[str] = [
        f'<line x1="253" y1="22" x2="253" y2="106" stroke="{BORDER_SUBTLE}" stroke-width="1"/>',
        f'<line x1="507" y1="22" x2="507" y2="106" stroke="{BORDER_SUBTLE}" stroke-width="1"/>',
    ]
    for x, value, label, note in cols:
        parts.append(
            f'<text x="{x}" y="58" fill="{TEXT_PRIMARY}" font-size="36" font-weight="700">{escape(value)}</text>'
            f'<text x="{x}" y="82" fill="{TEXT_SECONDARY}" font-size="13" font-weight="400">{escape(label)}</text>'
            f'<text x="{x}" y="102" fill="{TEXT_MUTED}" font-size="11" font-weight="400">{escape(note)}</text>'
        )

    return _svg_wrapper(
        width=760,
        height=128,
        title_id="stats-title",
        title=title,
        desc_id="stats-desc",
        desc=desc,
        font_css=font_css,
        body="".join(parts),
    )


def _build_week_columns(daily: list[dict[str, Any]]) -> list[list[dict[str, Any] | None]]:
    """Arrange 365 UTC days into Sunday-first 7-row week columns with None padding."""
    first_date = date.fromisoformat(daily[0]["date"])
    first_row = (first_date.weekday() + 1) % 7  # Sun=0, Mon=1, ..., Sat=6
    cells: list[dict[str, Any] | None] = [None] * first_row + list(daily)
    while len(cells) % 7 != 0:
        cells.append(None)
    return [cells[i : i + 7] for i in range(0, len(cells), 7)]


def render_contributions_svg(data: dict[str, Any], *, font_css: str = "") -> bytes:
    cw = data["contribution_window"]
    daily = cw["daily_contributions"]
    weeks = _build_week_columns(daily)

    split = min(27, len(weeks))
    bands = (weeks[:split], weeks[split:])

    col_step = 24
    row_step = 18
    left_x = 70
    band_ys = (84, 240)
    parts: list[str] = [
        f'<text x="28" y="34" fill="{TEXT_PRIMARY}" font-size="12" font-weight="700">CONTRIBUTIONS</text>',
        f'<text x="732" y="34" fill="{TEXT_SECONDARY}" font-size="11" text-anchor="end">'
        f'{escape(cw["from_date"])} to {escape(cw["through_date"])} \u00b7 UTC</text>',
        f'<line x1="28" y1="46" x2="732" y2="46" stroke="{BORDER_SUBTLE}" stroke-width="1"/>',
    ]

    for b_idx, band_weeks in enumerate(bands):
        if not band_weeks:
            continue
        base_y = band_ys[b_idx]
        # Weekday labels on alternating rows for crisp readability.
        for row_idx, label in ((0, "Sun"), (2, "Tue"), (4, "Thu"), (6, "Sat")):
            parts.append(
                f'<text x="28" y="{base_y + row_idx * row_step}" fill="{TEXT_MUTED}" font-size="10">{label}</text>'
            )

        # Collect candidate month labels: every week containing day 1 of a month
        # takes priority (e.g. Jan over a partial starting Dec week).
        candidates: list[tuple[int, int, bool]] = []  # (cx, month_num, is_first_of_month)
        for w_idx, week in enumerate(band_weeks):
            cx = left_x + w_idx * col_step
            month_first: int | None = None
            for cell in week:
                if cell is None:
                    continue
                d = date.fromisoformat(cell["date"])
                if d.day == 1:
                    month_first = d.month
                    break
            if month_first is not None:
                candidates.append((cx, month_first, True))
            elif w_idx == 0:
                first_cell = next((c for c in week if c is not None), None)
                if first_cell is not None:
                    candidates.append((cx, date.fromisoformat(first_cell["date"]).month, False))

        # Keep labels without overlap, prioritizing full-month (day==1) transitions.
        placed: list[tuple[int, int]] = []
        for cx, month_num, is_full in sorted(candidates, key=lambda c: (not c[2], c[0])):
            if all(abs(cx - px) >= 34 for px, _pm in placed):
                placed.append((cx, month_num))

        for cx, month_num in sorted(placed, key=lambda p: p[0]):
            parts.append(
                f'<text x="{cx}" y="{base_y - 18}" fill="{TEXT_SECONDARY}" font-size="10" text-anchor="middle">'
                f'{MONTH_ABBR[month_num]}</text>'
            )

        for w_idx, week in enumerate(band_weeks):
            cx = left_x + w_idx * col_step
            for r_idx, cell in enumerate(week):
                if cell is None:
                    continue
                symbol, color = _classify_intensity(cell["count"])
                cy = base_y + r_idx * row_step
                parts.append(
                    f'<text x="{cx}" y="{cy}" fill="{color}" font-size="13" font-weight="700" '
                    f'text-anchor="middle">{escape(symbol)}</text>'
                )

    # Bottom separator + explicit ASCII intensity legend.
    parts.append(f'<line x1="28" y1="364" x2="732" y2="364" stroke="{BORDER_SUBTLE}" stroke-width="1"/>')
    parts.append(f'<text x="28" y="388" fill="{TEXT_MUTED}" font-size="10">Intensity</text>')
    lx = 104
    for _low, _high, symbol, color, label in INTENSITY_BINS:
        parts.append(
            f'<text x="{lx}" y="388" fill="{color}" font-size="13" font-weight="700">{escape(symbol)}</text>'
            f'<text x="{lx + 14}" y="388" fill="{TEXT_SECONDARY}" font-size="10">{escape(label)}</text>'
        )
        lx += 58
    parts.append(
        f'<text x="732" y="388" fill="{TEXT_MUTED}" font-size="10" text-anchor="end">'
        f'Blank = outside window</text>'
    )

    title = f"Contribution calendar for {data['login']} ({cw['from_date']} to {cw['through_date']})"
    desc = (
        f"ASCII-style weekday-aligned calendar of all 365 completed UTC days "
        f"({cw['contribution_total']} total GitHub-reported contributions). "
        f"Fixed bins: 0 middle-dot, 1-2 colon, 3-5 plus, 6-9 asterisk, 10+ hash."
    )

    return _svg_wrapper(
        width=760,
        height=408,
        title_id="contrib-title",
        title=title,
        desc_id="contrib-desc",
        desc=desc,
        font_css=font_css,
        body="".join(parts),
    )


def render_languages_svg(data: dict[str, Any], *, font_css: str = "") -> bytes:
    langs = data["languages"]
    rs = data["repository_scope"]
    eligible_repos = rs["repository_count"]
    analyzed_repos = langs["analyzed_repository_count"]
    if analyzed_repos != eligible_repos:
        raise DataValidationError(
            f"analyzed_repository_count ({analyzed_repos}) does not match "
            f"repository_scope.repository_count ({eligible_repos})."
        )

    by_repo = sorted(
        langs["by_repository"],
        key=lambda item: (-item["repository_count"], item["name"].lower(), item["name"]),
    )

    title = f"Languages across projects for {data['login']}"
    desc = (
        f"Detected GitHub language/file-type presence across {eligible_repos} owned public "
        f"non-fork repositories (profile excluded, archived included). Counts overlap."
    )

    parts: list[str] = [
        f'<text x="28" y="34" fill="{TEXT_PRIMARY}" font-size="12" font-weight="700">LANGUAGES ACROSS PROJECTS</text>',
        f'<text x="732" y="34" fill="{TEXT_SECONDARY}" font-size="11" text-anchor="end">'
        f'{eligible_repos} eligible public non-fork repos</text>',
        f'<line x1="28" y1="46" x2="732" y2="46" stroke="{BORDER_SUBTLE}" stroke-width="1"/>',
    ]

    if eligible_repos == 0 or not by_repo:
        parts.append(
            f'<text x="380" y="102" fill="{TEXT_SECONDARY}" font-size="13" text-anchor="middle">'
            f'No language data</text>'
        )
        return _svg_wrapper(
            width=760,
            height=156,
            title_id="lang-title",
            title=title,
            desc_id="lang-desc",
            desc=desc,
            font_css=font_css,
            body="".join(parts),
        )

    shown = by_repo[:TOP_LANGUAGES]
    remaining_count = len(by_repo) - len(shown)

    parts.append(
        f'<text x="28" y="70" fill="{TEXT_MUTED}" font-size="10">Detected language</text>'
        f'<text x="218" y="70" fill="{TEXT_MUTED}" font-size="10">Repository presence</text>'
        f'<text x="732" y="70" fill="{TEXT_MUTED}" font-size="10" text-anchor="end">Repos</text>'
    )

    bar_x = 218
    bar_max_w = 420
    row_start_y = 98
    row_step = 28

    for idx, item in enumerate(shown):
        label = item["name"]
        count = item["repository_count"]
        y = row_start_y + idx * row_step
        bar_w = max(0.0, (count / eligible_repos) * bar_max_w)
        bar_color = LANGUAGE_BAR_COLORS[min(idx, len(LANGUAGE_BAR_COLORS) - 1)]
        display_label = label if len(label) <= 20 else label[:19] + "\u2026"

        parts.append(
            f'<text x="28" y="{y}" fill="{TEXT_PRIMARY}" font-size="12">'
            f'<title>{escape(label)}</title>{escape(display_label)}</text>'
            f'<rect x="{bar_x}" y="{y - 10}" width="{bar_max_w}" height="10" fill="{TRACK_BG}"/>'
            f'<rect x="{bar_x}" y="{y - 10}" width="{bar_w:.2f}" height="10" fill="{bar_color}"/>'
            f'<text x="732" y="{y}" fill="{TEXT_PRIMARY}" font-size="11" text-anchor="end">'
            f'{count} / {eligible_repos}</text>'
        )

    foot_y = row_start_y + len(shown) * row_step + 10
    if remaining_count > 0:
        plural = "language" if remaining_count == 1 else "languages"
        parts.append(
            f'<text x="28" y="{foot_y - 6}" fill="{TEXT_SECONDARY}" font-size="11">'
            f'{remaining_count} more {plural} detected</text>'
        )
        foot_y += 20

    parts.append(
        f'<line x1="28" y1="{foot_y - 14}" x2="732" y2="{foot_y - 14}" stroke="{BORDER_SUBTLE}" stroke-width="1"/>'
    )
    parts.append(
        f'<text x="28" y="{foot_y + 4}" fill="{TEXT_MUTED}" font-size="10">'
        f'Counts overlap \u2022 Owned public non-fork repos (profile excluded; includes archived).</text>'
    )

    total_height = foot_y + 24
    return _svg_wrapper(
        width=760,
        height=total_height,
        title_id="lang-title",
        title=title,
        desc_id="lang-desc",
        desc=desc,
        font_css=font_css,
        body="".join(parts),
    )


def render_all_dynamic_svgs(data: dict[str, Any], *, root: Path | None = None) -> dict[str, bytes]:
    validate_normalized_data(data)
    font_css = _load_font_css(root)
    return {
        "stats.svg": render_stats_svg(data, font_css=font_css),
        "contributions.svg": render_contributions_svg(data, font_css=font_css),
        "languages.svg": render_languages_svg(data, font_css=font_css),
    }


def generate_and_publish(
    input_path: Path,
    output_dir: Path,
    *,
    root: Path | None = None,
    expected_login: str | None = "osctoss",
) -> dict[str, tuple[str, int, str]]:
    """Validate input, render all 3 SVGs into staging, validate all, then replace safely."""
    if not input_path.is_file():
        raise FileNotFoundError(f"Normalized data file not found: {input_path.as_posix()}")

    data = json.loads(input_path.read_text(encoding="utf-8"))
    validate_normalized_data(data)

    if expected_login is not None and data["login"].lower() != expected_login.lower():
        raise DataValidationError(
            f"Refusing to render mismatched account {data['login']!r}; expected {expected_login!r}."
        )

    rendered = render_all_dynamic_svgs(data, root=root)

    output_dir.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=".stage-dynamic-", dir=str(output_dir)))
    results: dict[str, tuple[str, int, str]] = {}
    backups: dict[str, bytes | None] = {}

    try:
        # 1. Write & strictly validate every SVG in staging before touching live files.
        for name in DYNAMIC_FILES:
            staged_path = stage_dir / name
            staged_path.write_bytes(rendered[name])
            report = ValidationReport()
            validate_dynamic_svg(staged_path, report, strict_assets=True)
            if not report.ok:
                raise DataValidationError(
                    f"Generated {name} failed validation:\n- " + "\n- ".join(report.errors)
                )

        # 2. Backup existing files in memory for rollback on mid-publish failure.
        for name in DYNAMIC_FILES:
            target = output_dir / name
            backups[name] = target.read_bytes() if target.is_file() else None

        # 3. Replace only changed files.
        try:
            for name in DYNAMIC_FILES:
                target = output_dir / name
                content = rendered[name]
                sha = hashlib.sha256(content).hexdigest()
                if backups[name] == content:
                    results[name] = ("UNCHANGED", len(content), sha)
                    continue
                os.replace(stage_dir / name, target)
                results[name] = ("WROTE", len(content), sha)
        except Exception:
            for name, prev in backups.items():
                target = output_dir / name
                if prev is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(prev)
            raise
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render the three dynamic GitHub profile SVGs from a validated normalized JSON snapshot."
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to validated normalized JSON snapshot (e.g. .preview/github-data.json).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Write the allowlisted SVGs to assets/generated/dynamic/ (otherwise writes to .preview/dynamic/).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Explicit output directory (overrides default .preview/dynamic/ or --publish destination).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if args.output_dir is not None:
        out_dir = args.output_dir.resolve()
    elif args.publish:
        out_dir = root / "assets" / "generated" / "dynamic"
    else:
        out_dir = root / ".preview" / "dynamic"

    try:
        results = generate_and_publish(args.input, out_dir, root=root)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    for name in DYNAMIC_FILES:
        status, size, sha = results[name]
        print(f"[{status}] {(out_dir / name).as_posix()} ({size} bytes, sha256={sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
