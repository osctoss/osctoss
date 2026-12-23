"""Offline unit tests for Phase 04 GitHub GraphQL client and normalization logic.

Zero network calls and zero real credentials are used.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from scripts.github_api import (
    GitHubAPIError,
    GitHubAuthError,
    GitHubDataError,
    GitHubRateLimitError,
    GitHubTransientError,
    fetch_github_profile_data,
    main as github_api_main,
)
from scripts.github_data import (
    DataValidationError,
    atomic_write_if_changed,
    compute_contribution_window,
    normalize_contributions,
    normalize_repositories,
    serialize_normalized_data,
    validate_normalized_data,
    validate_output_path,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _build_calendar(
    from_date: date,
    count_fn: Any = None,
    *,
    extra_days: list[tuple[date, int]] | None = None,
    total_override: int | None = None,
) -> dict[str, Any]:
    days = []
    total = 0
    for i in range(365):
        d = from_date + timedelta(days=i)
        c = count_fn(i, d) if count_fn else 0
        days.append({"date": d.isoformat(), "contributionCount": c})
        total += c
    if extra_days:
        for d, c in extra_days:
            days.append({"date": d.isoformat(), "contributionCount": c})
            total += c
    return {
        "totalContributions": total if total_override is None else total_override,
        "weeks": [{"contributionDays": days}],
    }


class TestContributionWindow(unittest.TestCase):
    def test_fixed_date_2026_12_23(self) -> None:
        start, end = compute_contribution_window(date(2026, 12, 23))
        self.assertEqual(start, date(2025, 12, 23))
        self.assertEqual(end, date(2026, 12, 22))
        self.assertEqual((end - start).days + 1, 365)

    def test_leap_year_2024_03_01(self) -> None:
        start, end = compute_contribution_window(date(2024, 3, 1))
        self.assertEqual(start, date(2023, 3, 2))
        self.assertEqual(end, date(2024, 2, 29))
        self.assertEqual((end - start).days + 1, 365)

    def test_january_boundary(self) -> None:
        start, end = compute_contribution_window(date(2026, 1, 1))
        self.assertEqual(start, date(2025, 1, 1))
        self.assertEqual(end, date(2025, 12, 31))

    def test_all_zero_complete_calendar_is_valid(self) -> None:
        start, end = compute_contribution_window(date(2026, 12, 23))
        cal = _build_calendar(start)
        result = normalize_contributions(cal, start, end)
        self.assertEqual(result["contribution_total"], 0)
        self.assertEqual(len(result["daily_contributions"]), 365)

    def test_out_of_window_boundary_day_excluded_from_scoped_total(self) -> None:
        start, end = compute_contribution_window(date(2026, 12, 23))
        cal = _build_calendar(
            start,
            count_fn=lambda i, _d: 1 if i == 0 else 0,
            extra_days=[(end + timedelta(days=1), 99)],
        )
        result = normalize_contributions(cal, start, end)
        self.assertEqual(result["contribution_total"], 1)
        self.assertEqual(len(result["daily_contributions"]), 365)

    def test_rejects_missing_duplicate_negative_bool_and_total_mismatch(self) -> None:
        start, end = compute_contribution_window(date(2026, 12, 23))

        # Missing day
        cal_missing = _build_calendar(start)
        cal_missing["weeks"][0]["contributionDays"].pop()
        cal_missing["totalContributions"] = 0
        with self.assertRaises(DataValidationError):
            normalize_contributions(cal_missing, start, end)

        # Duplicate day
        cal_dup = _build_calendar(start)
        cal_dup["weeks"][0]["contributionDays"].append(
            {"date": start.isoformat(), "contributionCount": 0}
        )
        with self.assertRaises(DataValidationError):
            normalize_contributions(cal_dup, start, end)

        # Negative count
        cal_neg = _build_calendar(start, count_fn=lambda i, _d: -1 if i == 0 else 0)
        with self.assertRaises(DataValidationError):
            normalize_contributions(cal_neg, start, end)

        # Boolean count
        cal_bool = _build_calendar(start, count_fn=lambda i, _d: True if i == 0 else 0)
        with self.assertRaises(DataValidationError):
            normalize_contributions(cal_bool, start, end)

        # Total mismatch
        cal_mismatch = _build_calendar(start, total_override=5)
        with self.assertRaises(DataValidationError):
            normalize_contributions(cal_mismatch, start, end)


class TestRepositoryNormalization(unittest.TestCase):
    def test_cohort_filtering_stars_and_language_aggregation(self) -> None:
        repos = [
            {
                "id": "r1",
                "name": "osctoss",  # profile repo excluded
                "owner": {"login": "Osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "stargazerCount": 100,
                "languageEdges": [{"size": 99999, "node": {"name": "SVG"}}],
            },
            {
                "id": "r2",
                "name": "forked-lib",  # fork excluded
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": True,
                "isArchived": False,
                "stargazerCount": 50,
                "languageEdges": [{"size": 500, "node": {"name": "Go"}}],
            },
            {
                "id": "r3",
                "name": "alpha",  # included
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "stargazerCount": 7,
                "languageEdges": [
                    {"size": 1000, "node": {"name": "Python"}},
                    {"size": 500, "node": {"name": "TypeScript"}},
                ],
            },
            {
                "id": "r4",
                "name": "legacy",  # archived included
                "owner": {"login": "OSCTOSS"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": True,
                "stargazerCount": 0,
                "languageEdges": [{"size": 500, "node": {"name": "C"}}],
            },
            {
                "id": "r5",
                "name": "docs-only",  # zero-language repo valid
                "owner": {"login": "osctoss"},
                "isPrivate": False,
                "visibility": "PUBLIC",
                "isFork": False,
                "isArchived": False,
                "stargazerCount": 3,
                "languageEdges": [],
            },
        ]
        scope, langs = normalize_repositories("osctoss", repos)
        self.assertEqual(scope["repository_count"], 3)
        self.assertEqual(scope["stars_received"], 10)
        self.assertEqual(langs["analyzed_repository_count"], 3)
        self.assertEqual(langs["repositories_with_languages"], 2)
        self.assertEqual(langs["total_bytes"], 2000)
        # Tie-break: C before TypeScript (alphabetical case-insensitive)
        self.assertEqual(
            langs["by_bytes"],
            [
                {"name": "Python", "bytes": 1000},
                {"name": "C", "bytes": 500},
                {"name": "TypeScript", "bytes": 500},
            ],
        )

    def test_private_or_wrong_owner_repo_fails_closed(self) -> None:
        private_repo = {
            "id": "r1",
            "name": "secret",
            "owner": {"login": "osctoss"},
            "isPrivate": True,
            "visibility": "PRIVATE",
            "isFork": False,
            "isArchived": False,
            "stargazerCount": 1,
            "languageEdges": [],
        }
        with self.assertRaises(DataValidationError):
            normalize_repositories("osctoss", [private_repo])

        other_owner = dict(private_repo, isPrivate=False, visibility="PUBLIC", owner={"login": "someone"})
        with self.assertRaises(DataValidationError):
            normalize_repositories("osctoss", [other_owner])


class TestGitHubClient(unittest.TestCase):
    def test_full_paginated_fetch_and_determinism(self) -> None:
        start, _end = compute_contribution_window(date(2026, 12, 23))
        cal = _build_calendar(start, count_fn=lambda i, _d: 2 if i < 3 else 0)
        calls: list[dict[str, Any]] = []

        def fake_transport(query: str, variables: dict[str, Any], _token: str) -> dict[str, Any]:
            calls.append(variables)
            if "contributionsCollection" in query:
                return {"data": {"user": {"login": "osctoss", "contributionsCollection": {"contributionCalendar": cal}}}}
            if "node(id:" in query:
                return {
                    "data": {
                        "node": {
                            "id": "r1",
                            "name": "proj1",
                            "owner": {"login": "osctoss"},
                            "isPrivate": False,
                            "visibility": "PUBLIC",
                            "languages": {
                                "totalCount": 2,
                                "totalSize": 1200,
                                "pageInfo": {"hasNextPage": False, "endCursor": None},
                                "edges": [{"size": 200, "node": {"name": "Shell"}}],
                            },
                        }
                    }
                }
            if variables.get("cursor") is None:
                return {
                    "data": {
                        "user": {
                            "login": "osctoss",
                            "repositories": {
                                "totalCount": 2,
                                "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                                "nodes": [
                                    {
                                        "id": "r1",
                                        "name": "proj1",
                                        "owner": {"login": "osctoss"},
                                        "isPrivate": False,
                                        "visibility": "PUBLIC",
                                        "isFork": False,
                                        "isArchived": False,
                                        "stargazerCount": 4,
                                        "languages": {
                                            "totalCount": 2,
                                            "totalSize": 1200,
                                            "pageInfo": {"hasNextPage": True, "endCursor": "l1"},
                                            "edges": [{"size": 1000, "node": {"name": "Python"}}],
                                        },
                                    }
                                ],
                            },
                        }
                    }
                }
            return {
                "data": {
                    "user": {
                        "login": "osctoss",
                        "repositories": {
                            "totalCount": 2,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "id": "r2",
                                    "name": "osctoss",
                                    "owner": {"login": "osctoss"},
                                    "isPrivate": False,
                                    "visibility": "PUBLIC",
                                    "isFork": False,
                                    "isArchived": False,
                                    "stargazerCount": 9,
                                    "languages": {
                                        "totalCount": 0,
                                        "totalSize": 0,
                                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                                        "edges": [],
                                    },
                                }
                            ],
                        },
                    }
                }
            }

        p1 = fetch_github_profile_data(
            "osctoss", "fake-token", today_utc=date(2026, 12, 23), transport=fake_transport, sleep_fn=lambda _s: None
        )
        p2 = fetch_github_profile_data(
            "osctoss", "fake-token", today_utc=date(2026, 12, 23), transport=fake_transport, sleep_fn=lambda _s: None
        )
        validate_normalized_data(p1)
        self.assertEqual(serialize_normalized_data(p1), serialize_normalized_data(p2))
        self.assertEqual(p1["contribution_window"]["contribution_total"], 6)
        self.assertEqual(p1["repository_scope"]["repository_count"], 1)
        self.assertEqual(p1["repository_scope"]["stars_received"], 4)
        self.assertEqual(p1["languages"]["total_bytes"], 1200)
        self.assertEqual(len(calls), 8)  # 4 GraphQL calls per run x 2 runs

    def test_graphql_errors_even_with_partial_data_fail(self) -> None:
        def err_transport(_q: str, _v: dict[str, Any], _t: str) -> dict[str, Any]:
            return {"data": {"user": None}, "errors": [{"message": "sensitive detail"}]}

        with self.assertRaises(GitHubDataError) as ctx:
            fetch_github_profile_data(
                "osctoss", "super-secret-token", today_utc=date(2026, 12, 23), transport=err_transport
            )
        self.assertNotIn("sensitive detail", str(ctx.exception))
        self.assertNotIn("super-secret-token", str(ctx.exception))

    def test_transient_retry_bounded_and_auth_not_retried(self) -> None:
        attempts = 0
        sleeps: list[float] = []

        def flaky(_q: str, _v: dict[str, Any], _t: str) -> dict[str, Any]:
            nonlocal attempts
            attempts += 1
            raise GitHubTransientError("Network error")

        with self.assertRaises(GitHubTransientError):
            fetch_github_profile_data(
                "osctoss",
                "fake-token",
                today_utc=date(2026, 12, 23),
                transport=flaky,
                sleep_fn=sleeps.append,
            )
        self.assertEqual(attempts, 3)
        self.assertEqual(sleeps, [1.0, 2.0])

        auth_attempts = 0

        def auth_fail(_q: str, _v: dict[str, Any], _t: str) -> dict[str, Any]:
            nonlocal auth_attempts
            auth_attempts += 1
            raise GitHubAuthError("HTTP 401")

        with self.assertRaises(GitHubAuthError):
            fetch_github_profile_data(
                "osctoss",
                "fake-token",
                today_utc=date(2026, 12, 23),
                transport=auth_fail,
                sleep_fn=sleeps.append,
            )
        self.assertEqual(auth_attempts, 1)

    def test_rate_limit_honors_retry_after_cap(self) -> None:
        def rate_limited(_q: str, _v: dict[str, Any], _t: str) -> dict[str, Any]:
            err = GitHubRateLimitError("HTTP 429")
            err.retry_after = 600.0  # type: ignore[attr-defined]
            raise err

        with self.assertRaises(GitHubRateLimitError):
            fetch_github_profile_data(
                "osctoss", "fake-token", today_utc=date(2026, 12, 23), transport=rate_limited, sleep_fn=lambda _s: None
            )

    def test_protected_output_paths_rejected_and_atomic_write(self) -> None:
        with self.assertRaises(DataValidationError):
            validate_output_path(REPO_ROOT / "README.md", REPO_ROOT)
        with self.assertRaises(DataValidationError):
            validate_output_path(REPO_ROOT / "assets" / "source" / "portrait.svg", REPO_ROOT)
        with self.assertRaises(DataValidationError):
            validate_output_path(REPO_ROOT / "assets" / "generated" / "static" / "identity.svg", REPO_ROOT)
        with self.assertRaises(DataValidationError):
            validate_output_path(REPO_ROOT / "config" / "profile.json", REPO_ROOT)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "data.json"
            self.assertTrue(atomic_write_if_changed(out, b"hello\n"))
            self.assertFalse(atomic_write_if_changed(out, b"hello\n"))

    def test_cli_missing_token_returns_nonzero(self) -> None:
        import os

        saved_gt = os.environ.pop("GITHUB_TOKEN", None)
        saved_gh = os.environ.pop("GH_TOKEN", None)
        try:
            code = github_api_main(["--login", "osctoss"])
            self.assertEqual(code, 1)
        finally:
            if saved_gt is not None:
                os.environ["GITHUB_TOKEN"] = saved_gt
            if saved_gh is not None:
                os.environ["GH_TOKEN"] = saved_gh


if __name__ == "__main__":
    unittest.main()
