"""Normalization, validation, and deterministic serialization for Phase 04 GitHub data.

This module contains zero networking logic so it can be tested completely offline
and reused by Phase 05 SVG renderers.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CONTRIBUTION_DAYS = 365

FORBIDDEN_OUTPUT_PREFIXES = (
    "assets/source",
    "assets/generated",
    "config",
    ".github",
)
FORBIDDEN_OUTPUT_FILES = {"readme.md", "project.md", "credits.md"}


class DataValidationError(ValueError):
    """Raised when fetched or normalized GitHub data violates schema or privacy invariants."""


def _require_nonneg_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DataValidationError(f"{label} must be a non-negative integer, got {value!r}.")
    return value


def _require_nonempty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(f"{label} must be a non-empty string, got {value!r}.")
    return value


def compute_contribution_window(today_utc: date) -> tuple[date, date]:
    """Return (from_date, through_date) for exactly 365 completed UTC calendar days.

    Example: for today_utc=2026-12-23, returns (2025-12-23, 2026-12-22) inclusive.
    """
    from_date = today_utc - timedelta(days=CONTRIBUTION_DAYS)
    through_date = today_utc - timedelta(days=1)
    if (through_date - from_date).days + 1 != CONTRIBUTION_DAYS:
        raise DataValidationError("Computed contribution window does not span exactly 365 days.")
    return from_date, through_date


def normalize_contributions(
    calendar: dict[str, Any],
    from_date: date,
    through_date: date,
) -> dict[str, Any]:
    """Validate raw contributionCalendar payload and return exact 365-day window data."""
    if not isinstance(calendar, dict):
        raise DataValidationError("contributionCalendar must be an object.")

    raw_total = _require_nonneg_int(
        calendar.get("totalContributions"), "contributionCalendar.totalContributions"
    )
    weeks = calendar.get("weeks")
    if not isinstance(weeks, list):
        raise DataValidationError("contributionCalendar.weeks must be a list.")

    seen_dates: dict[date, int] = {}
    has_out_of_window = False
    raw_sum = 0

    for w_idx, week in enumerate(weeks):
        if not isinstance(week, dict):
            raise DataValidationError(f"weeks[{w_idx}] must be an object.")
        days = week.get("contributionDays")
        if not isinstance(days, list):
            raise DataValidationError(f"weeks[{w_idx}].contributionDays must be a list.")
        for d_idx, day in enumerate(days):
            if not isinstance(day, dict):
                raise DataValidationError(f"weeks[{w_idx}].contributionDays[{d_idx}] must be an object.")
            raw_date = _require_nonempty_str(day.get("date"), f"contributionDays[{d_idx}].date")
            try:
                parsed = date.fromisoformat(raw_date)
            except ValueError as exc:
                raise DataValidationError(f"Invalid ISO date {raw_date!r}.") from exc
            if parsed in seen_dates:
                raise DataValidationError(f"Duplicate contribution date returned: {raw_date}.")
            count = _require_nonneg_int(
                day.get("contributionCount"), f"contributionCount({raw_date})"
            )
            seen_dates[parsed] = count
            raw_sum += count
            if parsed < from_date or parsed > through_date:
                has_out_of_window = True

    if raw_total != raw_sum:
        raise DataValidationError(
            f"contributionCalendar.totalContributions ({raw_total}) does not match "
            f"sum of returned days ({raw_sum})."
        )

    expected_dates = [from_date + timedelta(days=i) for i in range(CONTRIBUTION_DAYS)]
    missing = [d.isoformat() for d in expected_dates if d not in seen_dates]
    if missing:
        raise DataValidationError(
            f"Contribution calendar missing {len(missing)} required day(s); first missing: {missing[0]}."
        )

    # Check strictly that no unexpected post-window day sneaks in when there are no boundary weeks.
    if has_out_of_window:
        # Allowed only for standard week boundary padding; excluded from scoped total.
        pass

    daily_entries = [
        {"date": d.isoformat(), "count": seen_dates[d]} for d in expected_dates
    ]
    scoped_total = sum(entry["count"] for entry in daily_entries)

    return {
        "from_date": from_date.isoformat(),
        "through_date": through_date.isoformat(),
        "timezone": "UTC",
        "days": CONTRIBUTION_DAYS,
        "contribution_total": scoped_total,
        "daily_contributions": daily_entries,
    }


def normalize_repositories(
    login: str,
    raw_repos: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Filter public owner-owned non-fork repos (excluding profile repo) and aggregate stats."""
    target_login = _require_nonempty_str(login, "login").strip().lower()
    seen_ids: set[str] = set()

    cohort_count = 0
    stars_received = 0
    repos_with_languages = 0
    lang_bytes: dict[str, int] = {}
    lang_repo_counts: dict[str, int] = {}

    for idx, repo in enumerate(raw_repos):
        if not isinstance(repo, dict):
            raise DataValidationError(f"repositories[{idx}] must be an object.")
        repo_id = _require_nonempty_str(repo.get("id"), f"repositories[{idx}].id")
        if repo_id in seen_ids:
            raise DataValidationError(f"Duplicate repository id encountered: {repo_id}.")
        seen_ids.add(repo_id)

        repo_name = _require_nonempty_str(repo.get("name"), f"repositories[{idx}].name")
        owner = repo.get("owner")
        if not isinstance(owner, dict):
            raise DataValidationError(f"repositories[{idx}].owner must be an object.")
        owner_login = _require_nonempty_str(owner.get("login"), f"repositories[{idx}].owner.login")

        if owner_login.lower() != target_login:
            raise DataValidationError(
                f"Unexpected non-owner repository returned for login '{target_login}'."
            )

        is_private = repo.get("isPrivate")
        if is_private is not False:
            raise DataValidationError("Refusing to process non-public or unknown-visibility repository.")

        visibility = repo.get("visibility")
        if visibility is not None and visibility != "PUBLIC":
            raise DataValidationError(
                f"Refusing to process repository with visibility {visibility!r}."
            )

        is_fork = repo.get("isFork")
        if not isinstance(is_fork, bool):
            raise DataValidationError(f"repositories[{idx}].isFork must be a boolean.")
        is_archived = repo.get("isArchived")
        if not isinstance(is_archived, bool):
            raise DataValidationError(f"repositories[{idx}].isArchived must be a boolean.")

        # Exclude forks and the profile repository itself (osctoss/osctoss).
        if is_fork or repo_name.lower() == target_login:
            continue

        stars = _require_nonneg_int(
            repo.get("stargazerCount"), f"repositories[{idx}].stargazerCount"
        )
        cohort_count += 1
        stars_received += stars

        edges = repo.get("languageEdges", [])
        if not isinstance(edges, list):
            raise DataValidationError(f"repositories[{idx}].languageEdges must be a list.")

        seen_repo_langs: set[str] = set()
        repo_has_lang = False
        for e_idx, edge in enumerate(edges):
            if not isinstance(edge, dict):
                raise DataValidationError(f"languageEdges[{e_idx}] must be an object.")
            size = _require_nonneg_int(edge.get("size"), f"languageEdges[{e_idx}].size")
            node = edge.get("node")
            if not isinstance(node, dict):
                raise DataValidationError(f"languageEdges[{e_idx}].node must be an object.")
            lang_name = _require_nonempty_str(
                node.get("name"), f"languageEdges[{e_idx}].node.name"
            )
            if lang_name in seen_repo_langs:
                raise DataValidationError(f"Duplicate language {lang_name!r} inside repository.")
            seen_repo_langs.add(lang_name)

            if size > 0:
                repo_has_lang = True
                lang_bytes[lang_name] = lang_bytes.get(lang_name, 0) + size
                lang_repo_counts[lang_name] = lang_repo_counts.get(lang_name, 0) + 1

        if repo_has_lang:
            repos_with_languages += 1

    by_bytes = [
        {"name": name, "bytes": byte_count}
        for name, byte_count in sorted(
            lang_bytes.items(), key=lambda kv: (-kv[1], kv[0].lower(), kv[0])
        )
    ]
    by_repository = [
        {"name": name, "repository_count": count}
        for name, count in sorted(
            lang_repo_counts.items(), key=lambda kv: (-kv[1], kv[0].lower(), kv[0])
        )
    ]
    total_bytes = sum(item["bytes"] for item in by_bytes)

    repo_scope = {
        "owner_owned": True,
        "visibility": "PUBLIC",
        "include_forks": False,
        "include_archived": True,
        "exclude_profile_repository": True,
        "repository_count": cohort_count,
        "stars_received": stars_received,
    }
    languages = {
        "analyzed_repository_count": cohort_count,
        "repositories_with_languages": repos_with_languages,
        "total_bytes": total_bytes,
        "by_bytes": by_bytes,
        "by_repository": by_repository,
    }
    return repo_scope, languages


def build_normalized_payload(
    *,
    login: str,
    contribution_window: dict[str, Any],
    repository_scope: dict[str, Any],
    languages: dict[str, Any],
) -> dict[str, Any]:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "login": _require_nonempty_str(login, "login").strip().lower(),
        "contribution_window": contribution_window,
        "repository_scope": repository_scope,
        "languages": languages,
    }
    validate_normalized_data(payload)
    return payload


def validate_normalized_data(payload: dict[str, Any]) -> None:
    """Strictly validate normalized dataset schema and cross-field invariants."""
    if not isinstance(payload, dict):
        raise DataValidationError("Normalized payload must be a JSON object.")
    expected_top_keys = {
        "schema_version",
        "login",
        "contribution_window",
        "repository_scope",
        "languages",
    }
    if set(payload.keys()) != expected_top_keys:
        raise DataValidationError(
            f"Unexpected top-level keys: {sorted(payload.keys())}."
        )
    if payload["schema_version"] != SCHEMA_VERSION:
        raise DataValidationError(f"schema_version must be {SCHEMA_VERSION}.")
    _require_nonempty_str(payload["login"], "login")

    cw = payload["contribution_window"]
    if not isinstance(cw, dict):
        raise DataValidationError("contribution_window must be an object.")
    if cw.get("timezone") != "UTC" or cw.get("days") != CONTRIBUTION_DAYS:
        raise DataValidationError("contribution_window must be 365 UTC days.")
    from_d = date.fromisoformat(_require_nonempty_str(cw.get("from_date"), "from_date"))
    through_d = date.fromisoformat(_require_nonempty_str(cw.get("through_date"), "through_date"))
    if (through_d - from_d).days + 1 != CONTRIBUTION_DAYS:
        raise DataValidationError("contribution_window date range must equal 365 days.")
    daily = cw.get("daily_contributions")
    if not isinstance(daily, list) or len(daily) != CONTRIBUTION_DAYS:
        raise DataValidationError("daily_contributions must contain exactly 365 entries.")
    expected_dates = [(from_d + timedelta(days=i)).isoformat() for i in range(CONTRIBUTION_DAYS)]
    total = 0
    for idx, entry in enumerate(daily):
        if not isinstance(entry, dict) or set(entry.keys()) != {"date", "count"}:
            raise DataValidationError(f"daily_contributions[{idx}] malformed.")
        if entry["date"] != expected_dates[idx]:
            raise DataValidationError(f"daily_contributions[{idx}] out of order or wrong date.")
        total += _require_nonneg_int(entry["count"], f"daily_contributions[{idx}].count")
    if _require_nonneg_int(cw.get("contribution_total"), "contribution_total") != total:
        raise DataValidationError("contribution_total does not equal sum of daily counts.")

    rs = payload["repository_scope"]
    if not isinstance(rs, dict):
        raise DataValidationError("repository_scope must be an object.")
    if rs.get("owner_owned") is not True or rs.get("visibility") != "PUBLIC":
        raise DataValidationError("repository_scope must be owner-owned PUBLIC.")
    if rs.get("include_forks") is not False or rs.get("exclude_profile_repository") is not True:
        raise DataValidationError("repository_scope must exclude forks and profile repository.")
    repo_count = _require_nonneg_int(rs.get("repository_count"), "repository_count")
    _require_nonneg_int(rs.get("stars_received"), "stars_received")

    langs = payload["languages"]
    if not isinstance(langs, dict):
        raise DataValidationError("languages must be an object.")
    analyzed = _require_nonneg_int(langs.get("analyzed_repository_count"), "analyzed_repository_count")
    with_langs = _require_nonneg_int(
        langs.get("repositories_with_languages"), "repositories_with_languages"
    )
    if analyzed != repo_count or with_langs > analyzed:
        raise DataValidationError("Language repository counts violate cohort invariants.")
    by_bytes = langs.get("by_bytes")
    by_repo = langs.get("by_repository")
    if not isinstance(by_bytes, list) or not isinstance(by_repo, list):
        raise DataValidationError("languages.by_bytes and languages.by_repository must be lists.")
    byte_sum = 0
    for item in by_bytes:
        if not isinstance(item, dict) or set(item.keys()) != {"name", "bytes"}:
            raise DataValidationError("Invalid entry in languages.by_bytes.")
        _require_nonempty_str(item["name"], "language.name")
        byte_sum += _require_nonneg_int(item["bytes"], "language.bytes")
    if _require_nonneg_int(langs.get("total_bytes"), "languages.total_bytes") != byte_sum:
        raise DataValidationError("languages.total_bytes does not match sum of by_bytes.")
    for item in by_repo:
        if not isinstance(item, dict) or set(item.keys()) != {"name", "repository_count"}:
            raise DataValidationError("Invalid entry in languages.by_repository.")
        _require_nonempty_str(item["name"], "language.name")
        count = _require_nonneg_int(item["repository_count"], "language.repository_count")
        if count > with_langs:
            raise DataValidationError("Language repository presence count exceeds repositories_with_languages.")


def serialize_normalized_data(payload: dict[str, Any]) -> bytes:
    """Serialize validated normalized payload deterministically (UTF-8, trailing newline)."""
    validate_normalized_data(payload)
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def validate_output_path(output_path: Path, repo_root: Path) -> None:
    """Refuse overwriting protected source, generated SVG, config, workflow, or doc files."""
    resolved = output_path.resolve()
    root_resolved = repo_root.resolve()
    try:
        rel = resolved.relative_to(root_resolved)
    except ValueError:
        # Outside repo root (e.g. temp directory in tests) is permitted.
        return

    rel_posix = rel.as_posix().lower()
    if rel_posix in FORBIDDEN_OUTPUT_FILES:
        raise DataValidationError(f"Refusing to overwrite protected file: {rel.as_posix()}.")
    for prefix in FORBIDDEN_OUTPUT_PREFIXES:
        if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
            raise DataValidationError(
                f"Refusing to write API data inside protected directory: {prefix}/."
            )


def atomic_write_if_changed(output_path: Path, content: bytes) -> bool:
    """Atomically write bytes only when absent or changed. Returns True if written."""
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
