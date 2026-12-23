"""Offline unit tests for Phase H2: Active Days, schema v2, and Recent Development Markdown."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from scripts.generate_recent import (
    EMPTY_STATE,
    main as generate_recent_main,
    render_recent_development_markdown,
)
from scripts.generate_stats import render_stats_svg
from scripts.github_data import (
    DataValidationError,
    compute_active_days,
    compute_contribution_window,
    normalize_recent_development,
    validate_normalized_data,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_v2_payload(
    *,
    entries: list[dict[str, Any]] | None = None,
    count_fn: Any = None,
    login: str = "example-user",
) -> dict[str, Any]:
    start, end = compute_contribution_window(date(2026, 12, 23))
    daily = []
    total = 0
    for i in range(365):
        d = start + timedelta(days=i)
        c = count_fn(i, d) if count_fn else 0
        daily.append({"date": d.isoformat(), "count": c})
        total += c
    if entries is None:
        entries = [
            {"name": "alpha_repo", "pushed_at": "2026-12-22T10:00:00Z", "primary_language": "Python"},
            {"name": "beta-web", "pushed_at": "2026-12-20T08:30:00Z", "primary_language": "TypeScript"},
            {"name": "notes", "pushed_at": "2026-12-18T12:00:00Z", "primary_language": None},
        ]
    return {
        "schema_version": 2,
        "login": login,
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
            "repository_count": 3,
            "stars_received": 0,
        },
        "languages": {
            "analyzed_repository_count": 3,
            "repositories_with_languages": 2,
            "total_bytes": 1500,
            "by_bytes": [{"name": "Python", "bytes": 1000}, {"name": "TypeScript", "bytes": 500}],
            "by_repository": [{"name": "Python", "repository_count": 1}, {"name": "TypeScript", "repository_count": 1}],
        },
        "recent_development": {
            "owner_owned": True,
            "visibility": "PUBLIC",
            "include_forks": False,
            "include_archived": False,
            "exclude_profile_repository": True,
            "max_entries": 3,
            "entries": entries,
        },
    }


class TestActiveDays(unittest.TestCase):
    def test_active_days_edge_cases(self) -> None:
        self.assertEqual(compute_active_days(_make_v2_payload()["contribution_window"]), 0)
        one = _make_v2_payload(count_fn=lambda i, _d: 100 if i == 5 else 0)
        self.assertEqual(compute_active_days(one["contribution_window"]), 1)
        all_days = _make_v2_payload(count_fn=lambda _i, _d: 1)
        self.assertEqual(compute_active_days(all_days["contribution_window"]), 365)

    def test_stats_svg_replaces_stars_with_active_days(self) -> None:
        data = _make_v2_payload(count_fn=lambda i, _d: 5 if i < 10 else 0)
        svg = render_stats_svg(data).decode("utf-8")
        self.assertIn(">50<", svg)  # 10 days x 5
        self.assertIn(">10<", svg)  # Active days
        self.assertIn("Active days", svg)
        self.assertNotIn("Stars received", svg)


class TestRecentDevelopmentAndSchemaV2(unittest.TestCase):
    def test_normalize_filters_archived_fork_profile_and_null_push(self) -> None:
        raw_repos = [
            {
                "name": "osctoss",  # profile excluded
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "pushedAt": "2026-12-22T23:00:00Z",
                "primaryLanguage": {"name": "Python"},
            },
            {
                "name": "old-archived",  # archived excluded from recent only
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": True,
                "pushedAt": "2026-12-22T22:00:00Z",
                "primaryLanguage": {"name": "Python"},
            },
            {
                "name": "my-fork",  # fork excluded
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": True,
                "isArchived": False,
                "pushedAt": "2026-12-22T21:00:00Z",
                "primaryLanguage": {"name": "Go"},
            },
            {
                "name": "empty-repo",  # null pushedAt excluded
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "pushedAt": None,
                "primaryLanguage": None,
            },
            {
                "name": "zeta",
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "pushedAt": "2026-12-20T05:30:00+05:30",  # 2026-12-20T00:00:00Z
                "primaryLanguage": {"name": "TypeScript"},
            },
            {
                "name": "Alpha",
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "pushedAt": "2026-12-20T00:00:00Z",  # tie with zeta -> Alpha first
                "primaryLanguage": None,
            },
        ]
        rd = normalize_recent_development("osctoss", raw_repos)
        self.assertEqual(
            [e["name"] for e in rd["entries"]],
            ["Alpha", "zeta"],
        )
        self.assertEqual(rd["entries"][0]["pushed_at"], "2026-12-20T00:00:00Z")
        self.assertIsNone(rd["entries"][0]["primary_language"])

    def test_v1_rejected_for_recent_markdown_and_v2_renders_escaped_links(self) -> None:
        v2 = _make_v2_payload()
        validate_normalized_data(v2)
        md = render_recent_development_markdown(v2)
        self.assertEqual(
            md,
            "- [alpha\\_repo](https://github.com/example-user/alpha_repo) \u00b7 Python \u00b7 2026-12-22\n"
            "- [beta-web](https://github.com/example-user/beta-web) \u00b7 TypeScript \u00b7 2026-12-20\n"
            "- [notes](https://github.com/example-user/notes) \u00b7 2026-12-18\n",
        )

        # Empty v2 renders neutral empty state.
        empty_v2 = _make_v2_payload(entries=[])
        self.assertEqual(render_recent_development_markdown(empty_v2), EMPTY_STATE)

        # v1 fails clearly for recent renderer.
        v1 = dict(v2)
        v1["schema_version"] = 1
        v1.pop("recent_development")
        validate_normalized_data(v1)
        with self.assertRaises(DataValidationError):
            render_recent_development_markdown(v1)

    def test_rejects_unsafe_repo_names_duplicates_unsorted_and_over_cap(self) -> None:
        bad_name = _make_v2_payload(
            entries=[{"name": "../evil", "pushed_at": "2026-12-22T00:00:00Z", "primary_language": None}]
        )
        with self.assertRaises(DataValidationError):
            validate_normalized_data(bad_name)

        unsorted = _make_v2_payload(
            entries=[
                {"name": "older", "pushed_at": "2026-12-19T00:00:00Z", "primary_language": None},
                {"name": "newer", "pushed_at": "2026-12-21T00:00:00Z", "primary_language": None},
            ]
        )
        with self.assertRaises(DataValidationError):
            validate_normalized_data(unsorted)

        dup = _make_v2_payload(
            entries=[
                {"name": "Same", "pushed_at": "2026-12-21T00:00:00Z", "primary_language": None},
                {"name": "same", "pushed_at": "2026-12-20T00:00:00Z", "primary_language": None},
            ]
        )
        with self.assertRaises(DataValidationError):
            validate_normalized_data(dup)

        over_cap = _make_v2_payload(
            entries=[
                {"name": f"r{i}", "pushed_at": f"2026-12-{22 - i:02d}T00:00:00Z", "primary_language": None}
                for i in range(4)
            ]
        )
        with self.assertRaises(DataValidationError):
            validate_normalized_data(over_cap)

    def test_cli_refuses_readme_and_writes_atomically_in_scratch(self) -> None:
        v2 = _make_v2_payload()
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "v2.json"
            in_path.write_text(json.dumps(v2), encoding="utf-8")
            out_path = Path(tmp) / "recent.md"

            self.assertEqual(
                generate_recent_main(["--input", str(in_path), "--output", str(REPO_ROOT / "README.md")]),
                1,
            )
            self.assertEqual(generate_recent_main(["--input", str(in_path), "--output", str(out_path)]), 0)
            self.assertEqual(generate_recent_main(["--input", str(in_path), "--output", str(out_path)]), 0)
            self.assertTrue(out_path.is_file())


if __name__ == "__main__":
    unittest.main()
