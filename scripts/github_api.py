"""Standard-library authenticated GitHub GraphQL client for Phase 04.

Reads token strictly from ``GITHUB_TOKEN`` (optional ``GH_TOKEN`` fallback).
Contacts only ``https://api.github.com/graphql`` with redirects disabled so
credentials can never be forwarded to another origin. Never logs or persists
tokens, request headers, or raw response bodies.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from scripts.github_data import (
    DataValidationError,
    atomic_write_if_changed,
    build_normalized_payload,
    compute_contribution_window,
    normalize_contributions,
    normalize_recent_development,
    normalize_repositories,
    serialize_normalized_data,
    validate_normalized_data,
    validate_output_path,
)

GRAPHQL_ENDPOINT = "https://api.github.com/graphql"
USER_AGENT = "osctoss-profile-generator/0.4"
REQUEST_TIMEOUT_SECONDS = 20
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 30
MAX_PAGES = 100
REPO_PAGE_SIZE = 50
LANG_PAGE_SIZE = 50

CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    login
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
""".strip()

REPOS_QUERY = """
query($login: String!, $pageSize: Int!, $cursor: String, $langPageSize: Int!) {
  user(login: $login) {
    login
    repositories(first: $pageSize, after: $cursor, ownerAffiliations: [OWNER], privacy: PUBLIC) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        name
        owner {
          login
        }
        isPrivate
        visibility
        isFork
        isArchived
        stargazerCount
        pushedAt
        primaryLanguage {
          name
        }
        languages(first: $langPageSize) {
          totalCount
          totalSize
          pageInfo {
            hasNextPage
            endCursor
          }
          edges {
            size
            node {
              name
            }
          }
        }
      }
    }
  }
}
""".strip()

REPO_LANGUAGES_QUERY = """
query($id: ID!, $langPageSize: Int!, $cursor: String) {
  node(id: $id) {
    ... on Repository {
      id
      name
      owner {
        login
      }
      isPrivate
      visibility
      languages(first: $langPageSize, after: $cursor) {
        totalCount
        totalSize
        pageInfo {
          hasNextPage
          endCursor
        }
        edges {
          size
          node {
            name
          }
        }
      }
    }
  }
}
""".strip()


class GitHubAPIError(RuntimeError):
    """Base safe error raised without secrets or raw payload dumps."""


class GitHubAuthError(GitHubAPIError):
    """Missing, invalid, or unauthorized token (non-retryable)."""


class GitHubRateLimitError(GitHubAPIError):
    """Rate limit exceeded or retry budget exhausted."""


class GitHubTransientError(GitHubAPIError):
    """Transient network, timeout, or 5xx error."""


class GitHubDataError(GitHubAPIError):
    """Malformed payload, GraphQL errors, missing user, or pagination failure."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        raise GitHubAPIError(f"Refusing HTTP redirect ({code}) from GitHub API endpoint.")


TransportFn = Callable[[str, dict[str, Any], str], dict[str, Any]]
SleepFn = Callable[[float], None]


def get_token_from_env() -> str:
    """Read token strictly from environment without prompting or printing it."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    token = token.strip()
    if not token:
        raise GitHubAuthError(
            "Missing GitHub API token. Set GITHUB_TOKEN in the environment for live requests."
        )
    return token


def _safe_retry_after(headers: Any) -> float | None:
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        seconds = float(raw)
        return seconds if seconds >= 0 else None
    except ValueError:
        return None


def _default_transport(query: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
    parsed = urlparse(GRAPHQL_ENDPOINT)
    if parsed.scheme != "https" or parsed.netloc != "api.github.com":
        raise GitHubAPIError("Invalid GraphQL endpoint configuration.")

    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_ENDPOINT,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    opener = urllib.request.build_opener(_NoRedirectHandler())
    try:
        with opener.open(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        retry_after = _safe_retry_after(exc.headers)
        if status == 401:
            raise GitHubAuthError("GitHub API authentication failed (HTTP 401).") from None
        if status == 429:
            err = GitHubRateLimitError("GitHub API rate limit reached (HTTP 429).")
            err.retry_after = retry_after  # type: ignore[attr-defined]
            raise err from None
        if status == 403:
            remaining = exc.headers.get("X-RateLimit-Remaining") if exc.headers else None
            if remaining == "0" or retry_after is not None:
                err = GitHubRateLimitError("GitHub API rate limit reached (HTTP 403).")
                err.retry_after = retry_after  # type: ignore[attr-defined]
                raise err from None
            raise GitHubAuthError("GitHub API access forbidden (HTTP 403).") from None
        if 500 <= status <= 599:
            raise GitHubTransientError(f"GitHub API server error (HTTP {status}).") from None
        raise GitHubAPIError(f"GitHub API request failed (HTTP {status}).") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise GitHubTransientError("Network error or timeout contacting GitHub API.") from None

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubDataError("GitHub API returned invalid JSON.") from None

    if not isinstance(payload, dict):
        raise GitHubDataError("GitHub API response root must be a JSON object.")
    return payload


def _execute_graphql(
    query: str,
    variables: dict[str, Any],
    token: str,
    *,
    transport: TransportFn,
    sleep_fn: SleepFn,
) -> dict[str, Any]:
    last_err: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = transport(query, variables, token)
        except (GitHubAuthError, GitHubDataError):
            raise
        except GitHubRateLimitError as exc:
            last_err = exc
            wait_s = getattr(exc, "retry_after", None)
            if attempt >= MAX_ATTEMPTS or wait_s is None or wait_s > MAX_RETRY_WAIT_SECONDS:
                raise
            sleep_fn(wait_s)
            continue
        except GitHubTransientError as exc:
            last_err = exc
            if attempt >= MAX_ATTEMPTS:
                raise
            sleep_fn(float(2 ** (attempt - 1)))
            continue

        if not isinstance(response, dict):
            raise GitHubDataError("GraphQL transport returned a non-object response.")

        errors = response.get("errors")
        if errors:
            # Never print raw error messages that might expose private metadata.
            raise GitHubDataError(
                f"GitHub GraphQL returned {len(errors) if isinstance(errors, list) else 1} error(s)."
            )

        data = response.get("data")
        if not isinstance(data, dict):
            raise GitHubDataError("GitHub GraphQL response missing 'data' object.")
        return data

    raise GitHubTransientError(f"GitHub API request failed after {MAX_ATTEMPTS} attempts.") from last_err


def _verify_user_login(data: dict[str, Any], expected_login: str) -> dict[str, Any]:
    user = data.get("user")
    if user is None or not isinstance(user, dict):
        raise GitHubDataError(f"GitHub user '{expected_login}' was not found or unavailable.")
    returned_login = user.get("login")
    if not isinstance(returned_login, str) or returned_login.lower() != expected_login.lower():
        raise GitHubDataError("Returned GitHub login does not match requested login.")
    return user


def _fetch_remaining_languages(
    repo_id: str,
    expected_login: str,
    initial_lang_conn: dict[str, Any],
    token: str,
    *,
    transport: TransportFn,
    sleep_fn: SleepFn,
) -> list[dict[str, Any]]:
    edges = list(initial_lang_conn.get("edges") or [])
    page_info = initial_lang_conn.get("pageInfo") or {}
    expected_count = initial_lang_conn.get("totalCount")
    seen_cursors: set[str] = set()

    pages = 1
    while page_info.get("hasNextPage"):
        pages += 1
        if pages > MAX_PAGES:
            raise GitHubDataError("Language pagination exceeded maximum allowed pages.")
        cursor = page_info.get("endCursor")
        if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
            raise GitHubDataError("Invalid or repeated cursor during language pagination.")
        seen_cursors.add(cursor)

        data = _execute_graphql(
            REPO_LANGUAGES_QUERY,
            {"id": repo_id, "langPageSize": LANG_PAGE_SIZE, "cursor": cursor},
            token,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        node = data.get("node")
        if not isinstance(node, dict):
            raise GitHubDataError("Repository node missing during language pagination.")
        owner = node.get("owner")
        if (
            node.get("isPrivate") is not False
            or (node.get("visibility") is not None and node.get("visibility") != "PUBLIC")
            or not isinstance(owner, dict)
            or str(owner.get("login", "")).lower() != expected_login.lower()
        ):
            raise GitHubDataError("Repository ownership/visibility check failed during pagination.")

        conn = node.get("languages")
        if not isinstance(conn, dict):
            raise GitHubDataError("Missing languages connection during pagination.")
        edges.extend(list(conn.get("edges") or []))
        page_info = conn.get("pageInfo") or {}

    if isinstance(expected_count, int) and not isinstance(expected_count, bool):
        if len(edges) != expected_count:
            raise GitHubDataError(
                f"Language edge count mismatch: expected {expected_count}, got {len(edges)}."
            )
    return edges


def fetch_github_profile_data(
    login: str,
    token: str,
    *,
    today_utc: date | None = None,
    transport: TransportFn = _default_transport,
    sleep_fn: SleepFn = time.sleep,
) -> dict[str, Any]:
    """Fetch, validate, and normalize 365-day contributions and public cohort stats."""
    target_login = login.strip()
    if not target_login:
        raise GitHubDataError("GitHub login must be non-empty.")
    if not token or not token.strip():
        raise GitHubAuthError("Missing GitHub API token.")

    ref_today = today_utc if today_utc is not None else datetime.now(timezone.utc).date()
    from_date, through_date = compute_contribution_window(ref_today)
    from_iso = f"{from_date.isoformat()}T00:00:00Z"
    to_iso = f"{through_date.isoformat()}T23:59:59Z"

    # 1. Contributions (365 completed UTC days).
    contrib_data = _execute_graphql(
        CONTRIBUTIONS_QUERY,
        {"login": target_login, "from": from_iso, "to": to_iso},
        token,
        transport=transport,
        sleep_fn=sleep_fn,
    )
    user = _verify_user_login(contrib_data, target_login)
    collection = user.get("contributionsCollection")
    if not isinstance(collection, dict) or not isinstance(collection.get("contributionCalendar"), dict):
        raise GitHubDataError("Contribution calendar missing from GraphQL response.")
    contribution_window = normalize_contributions(
        collection["contributionCalendar"], from_date, through_date
    )

    # 2. Paginated public owner-owned repositories.
    raw_repos: list[dict[str, Any]] = []
    seen_cursors: set[str] = set()
    cursor: str | None = None
    expected_repo_total: int | None = None

    for page in range(1, MAX_PAGES + 1):
        repo_data = _execute_graphql(
            REPOS_QUERY,
            {
                "login": target_login,
                "pageSize": REPO_PAGE_SIZE,
                "cursor": cursor,
                "langPageSize": LANG_PAGE_SIZE,
            },
            token,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        repo_user = _verify_user_login(repo_data, target_login)
        conn = repo_user.get("repositories")
        if not isinstance(conn, dict):
            raise GitHubDataError("Repositories connection missing from GraphQL response.")

        total_count = conn.get("totalCount")
        if isinstance(total_count, int) and not isinstance(total_count, bool):
            if expected_repo_total is None:
                expected_repo_total = total_count
            elif total_count != expected_repo_total:
                raise GitHubDataError("Repository totalCount changed during pagination.")

        nodes = conn.get("nodes")
        if not isinstance(nodes, list):
            raise GitHubDataError("Repositories nodes must be a list.")

        for node in nodes:
            if not isinstance(node, dict):
                raise GitHubDataError("Malformed repository node in GraphQL response.")
            lang_conn = node.get("languages")
            if not isinstance(lang_conn, dict):
                raise GitHubDataError("Missing languages connection on repository node.")

            is_fork = node.get("isFork")
            repo_name = str(node.get("name", ""))
            should_fetch_langs = (
                is_fork is False
                and node.get("isPrivate") is False
                and repo_name.lower() != target_login.lower()
            )
            if should_fetch_langs:
                lang_edges = _fetch_remaining_languages(
                    str(node.get("id", "")),
                    target_login,
                    lang_conn,
                    token,
                    transport=transport,
                    sleep_fn=sleep_fn,
                )
            else:
                lang_edges = []

            raw_repos.append(
                {
                    "id": node.get("id"),
                    "name": node.get("name"),
                    "owner": node.get("owner"),
                    "isPrivate": node.get("isPrivate"),
                    "visibility": node.get("visibility"),
                    "isFork": is_fork,
                    "isArchived": node.get("isArchived"),
                    "stargazerCount": node.get("stargazerCount"),
                    "pushedAt": node.get("pushedAt"),
                    "primaryLanguage": node.get("primaryLanguage"),
                    "languageEdges": lang_edges,
                }
            )

        page_info = conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        next_cursor = page_info.get("endCursor")
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
            raise GitHubDataError("Invalid or repeated cursor during repository pagination.")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        if page == MAX_PAGES:
            raise GitHubDataError("Repository pagination exceeded maximum allowed pages.")

    if expected_repo_total is not None and len(raw_repos) != expected_repo_total:
        raise GitHubDataError(
            f"Repository count mismatch: expected {expected_repo_total}, got {len(raw_repos)}."
        )

    repo_scope, languages = normalize_repositories(target_login, raw_repos)
    recent_development = normalize_recent_development(target_login, raw_repos)
    return build_normalized_payload(
        login=target_login,
        contribution_window=contribution_window,
        repository_scope=repo_scope,
        languages=languages,
        recent_development=recent_development,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch and normalize public-safe GitHub profile metrics via GraphQL."
    )
    parser.add_argument("--login", default="osctoss", help="GitHub account login (default: osctoss).")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional local output JSON path (e.g. .preview/github-data.json).",
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Optional ISO UTC date override YYYY-MM-DD for deterministic runs.",
    )
    parser.add_argument(
        "--validate-file",
        type=Path,
        default=None,
        help="Validate an existing normalized JSON file offline without network access.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent

    if args.validate_file is not None:
        try:
            payload = json.loads(args.validate_file.read_text(encoding="utf-8"))
            validate_normalized_data(payload)
            print(f"[VALID] {args.validate_file.as_posix()} (schema_version={payload['schema_version']})")
            return 0
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1

    try:
        today_utc = date.fromisoformat(args.today) if args.today else None
        if args.output is not None:
            validate_output_path(args.output, repo_root)
        token = get_token_from_env()
        payload = fetch_github_profile_data(args.login, token, today_utc=today_utc)
        serialized = serialize_normalized_data(payload)
        if args.output is not None:
            changed = atomic_write_if_changed(args.output, serialized)
            status = "WROTE" if changed else "UNCHANGED"
            print(
                f"[{status}] {args.output.as_posix()} "
                f"({len(serialized)} bytes, contributions={payload['contribution_window']['contribution_total']}, "
                f"repos={payload['repository_scope']['repository_count']})"
            )
        else:
            cw = payload["contribution_window"]
            rs = payload["repository_scope"]
            print(
                f"[OK] login={payload['login']} window={cw['from_date']}..{cw['through_date']} "
                f"contributions={cw['contribution_total']} repos={rs['repository_count']} "
                f"stars={rs['stars_received']}"
            )
        return 0
    except (GitHubAPIError, DataValidationError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
