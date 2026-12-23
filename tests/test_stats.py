"""Offline unit tests for the Phase 05 dynamic SVG visualization generators."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from scripts.generate_stats import (
    _build_week_columns,
    _classify_intensity,
    generate_and_publish,
    render_all_dynamic_svgs,
    render_contributions_svg,
    render_languages_svg,
    render_stats_svg,
)
from scripts.github_data import DataValidationError, compute_contribution_window
from scripts.validate import ValidationReport, validate_dynamic_svg

REPO_ROOT = Path(__file__).resolve().parent.parent
DYNAMIC_DIR = REPO_ROOT / "assets" / "generated" / "dynamic"


def _make_synthetic_dataset(
    *,
    today_utc: date = date(2026, 12, 23),
    count_fn: Any = None,
    by_bytes: list[dict[str, Any]] | None = None,
    by_repo: list[dict[str, Any]] | None = None,
    stars: int = 12,
    repos: int = 8,
) -> dict[str, Any]:
    start, end = compute_contribution_window(today_utc)
    daily = []
    total = 0
    for i in range(365):
        d = start + timedelta(days=i)
        c = count_fn(i, d) if count_fn else 0
        daily.append({"date": d.isoformat(), "count": c})
        total += c
    if by_bytes is None:
        by_bytes = [
            {"name": "Python", "bytes": 5000},
            {"name": "TypeScript", "bytes": 3000},
            {"name": "JavaScript", "bytes": 1000},
            {"name": "CSS", "bytes": 400},
            {"name": "HTML", "bytes": 300},
            {"name": "Shell", "bytes": 200},
            {"name": "Rust", "bytes": 60},
            {"name": "Go", "bytes": 40},
        ]
    if by_repo is None:
        by_repo = [
            {"name": "Python", "repository_count": 5},
            {"name": "TypeScript", "repository_count": 3},
            {"name": "JavaScript", "repository_count": 2},
            {"name": "CSS", "repository_count": 1},
            {"name": "HTML", "repository_count": 1},
            {"name": "Shell", "repository_count": 1},
            {"name": "Rust", "repository_count": 1},
            {"name": "Go", "repository_count": 1},
        ]
    total_bytes = sum(x["bytes"] for x in by_bytes)
    with_langs = repos if total_bytes > 0 else 0
    return {
        "schema_version": 1,
        "login": "osctoss",
        "contribution_window": {
            "from_date": start.isoformat(),
            "through_date": end.isoformat(),
            "timezone": "UTC",
            "days": 365,
            "contribution_total": total,
            "daily_contributions": daily,
        },
        "repository_scope": {
            "owner_owned": True,
            "visibility": "PUBLIC",
            "include_forks": False,
            "include_archived": True,
            "exclude_profile_repository": True,
            "repository_count": repos,
            "stars_received": stars,
        },
        "languages": {
            "analyzed_repository_count": repos,
            "repositories_with_languages": with_langs,
            "total_bytes": total_bytes,
            "by_bytes": by_bytes,
            "by_repository": by_repo,
        },
    }


class TestDynamicVisualizations(unittest.TestCase):
    def test_intensity_bin_boundaries(self) -> None:
        self.assertEqual(_classify_intensity(0)[0], "\u00b7")
        self.assertEqual(_classify_intensity(1)[0], ":")
        self.assertEqual(_classify_intensity(2)[0], ":")
        self.assertEqual(_classify_intensity(3)[0], "+")
        self.assertEqual(_classify_intensity(5)[0], "+")
        self.assertEqual(_classify_intensity(6)[0], "*")
        self.assertEqual(_classify_intensity(9)[0], "*")
        self.assertEqual(_classify_intensity(10)[0], "#")
        self.assertEqual(_classify_intensity(42)[0], "#")

    def test_week_columns_contain_exact_365_days_sunday_first(self) -> None:
        data = _make_synthetic_dataset(today_utc=date(2024, 3, 1))
        daily = data["contribution_window"]["daily_contributions"]
        weeks = _build_week_columns(daily)
        non_null = [cell for week in weeks for cell in week if cell is not None]
        self.assertEqual(len(non_null), 365)
        # First populated row matches Sunday=0 mapping.
        first_date = date.fromisoformat(daily[0]["date"])
        expected_row = (first_date.weekday() + 1) % 7
        self.assertIsNotNone(weeks[0][expected_row])
        for i in range(expected_row):
            self.assertIsNone(weeks[0][i])

    def test_stats_svg_labels_honest_and_exact_values(self) -> None:
        data = _make_synthetic_dataset(count_fn=lambda i, _d: 2 if i < 15 else 0, stars=7, repos=4)
        svg = render_stats_svg(data).decode("utf-8")
        self.assertIn(">30<", svg)  # 15 days x 2 contributions
        self.assertIn(">4<", svg)
        self.assertIn(">15<", svg)  # Active days
        self.assertIn("Active days", svg)
        self.assertNotIn("Stars received", svg)
        self.assertIn("Last 365 completed UTC days", svg)
        self.assertNotIn("all-time", svg.lower())
        self.assertNotIn("commits", svg.lower())
        ET.fromstring(svg)

    def test_contributions_all_zero_renders_legibly(self) -> None:
        data = _make_synthetic_dataset()
        svg = render_contributions_svg(data).decode("utf-8")
        self.assertEqual(svg.count('font-size="13" font-weight="700" text-anchor="middle">\u00b7</text>'), 365)
        ET.fromstring(svg)

    def test_languages_presence_ranking_and_empty_state(self) -> None:
        by_bytes = [
            {"name": "Jupyter Notebook", "bytes": 9000},
            {"name": "TypeScript", "bytes": 1000},
        ]
        by_repo = [
            {"name": "Python", "repository_count": 7},
            {"name": "HTML", "repository_count": 7},
            {"name": "CSS", "repository_count": 6},
            {"name": "JavaScript", "repository_count": 5},
            {"name": "Jupyter Notebook", "repository_count": 3},
            {"name": "TypeScript", "repository_count": 2},
            {"name": "Dart", "repository_count": 1},
            {"name": "C++", "repository_count": 1},
            {"name": "C", "repository_count": 1},
            {"name": "CMake", "repository_count": 1},
        ]
        data = _make_synthetic_dataset(by_bytes=by_bytes, by_repo=by_repo, repos=12, stars=0)
        data["languages"]["repositories_with_languages"] = 12
        svg = render_languages_svg(data).decode("utf-8")
        self.assertIn("LANGUAGES ACROSS PROJECTS", svg)
        # Alphabetical tie-break: HTML before Python (both 7 / 12)
        self.assertLess(svg.index(">HTML<"), svg.index(">Python<"))
        self.assertIn("7 / 12", svg)
        self.assertIn("2 more languages detected", svg)
        # No byte totals, MB/kB summary, or Other summed bar
        self.assertNotIn("Other", svg)
        self.assertNotIn("MB", svg)
        self.assertNotIn("kB", svg)
        ET.fromstring(svg)

        empty = _make_synthetic_dataset(by_bytes=[], by_repo=[], repos=0, stars=0)
        empty_svg = render_languages_svg(empty).decode("utf-8")
        self.assertIn("No language data", empty_svg)
        self.assertNotIn("0 / 0", empty_svg)
        self.assertNotIn("NaN", empty_svg)
        ET.fromstring(empty_svg)

    def test_calendar_prioritizes_january_over_partial_december(self) -> None:
        data = _make_synthetic_dataset(today_utc=date(2026, 12, 23))
        svg = render_contributions_svg(data).decode("utf-8")
        self.assertIn(">Jan<", svg)
        self.assertIn(">Feb<", svg)
        self.assertIn("#707070", svg)
        ET.fromstring(svg)

    def test_xml_escaping_and_determinism(self) -> None:
        data = _make_synthetic_dataset(
            by_bytes=[{"name": 'Lang <"X"> & Y', "bytes": 100}],
            by_repo=[{"name": 'Lang <"X"> & Y', "repository_count": 1}],
            repos=1,
        )
        first = render_all_dynamic_svgs(data)
        second = render_all_dynamic_svgs(data)
        self.assertEqual(first, second)
        for name, raw in first.items():
            ET.fromstring(raw)

    def test_publish_refuses_mismatched_login_and_preserves_existing(self) -> None:
        data = _make_synthetic_dataset()
        data["login"] = "someone-else"
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "input.json"
            out_dir = Path(tmp) / "out"
            out_dir.mkdir()
            sentinel = b"<!-- keep -->"
            (out_dir / "stats.svg").write_bytes(sentinel)
            in_path.write_text(json.dumps(data), encoding="utf-8")

            with self.assertRaises(DataValidationError):
                generate_and_publish(in_path, out_dir, expected_login="osctoss")
            self.assertEqual((out_dir / "stats.svg").read_bytes(), sentinel)

    def test_published_real_dynamic_svgs_pass_strict_validator(self) -> None:
        for name in ("stats.svg", "contributions.svg", "languages.svg"):
            path = DYNAMIC_DIR / name
            report = ValidationReport()
            validate_dynamic_svg(path, report, strict_assets=True)
            self.assertTrue(report.ok, report.errors)

    def test_validator_rejects_script_and_external_url(self) -> None:
        bad = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><title>t</title><desc>d</desc><script>alert(1)</script></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.svg"
            path.write_text(bad, encoding="utf-8")
            report = ValidationReport()
            validate_dynamic_svg(path, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("disallowed element <script>", "\n".join(report.errors))


if __name__ == "__main__":
    unittest.main()
