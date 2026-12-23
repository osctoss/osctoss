# GitHub Data & Metric Definitions (Phase 04)

This document defines the exact API scope, metric semantics, normalized schema, and resilience rules implemented in [scripts/github_api.py](../scripts/github_api.py) and [scripts/github_data.py](../scripts/github_data.py).

## 1. Account & Endpoint

- **Endpoint:** `https://api.github.com/graphql` (fixed, HTTPS-only, redirects refused).
- **Target login:** `osctoss` (passed via `--login`; returned login verified case-insensitively).
- **Authentication:** `GITHUB_TOKEN` environment variable (optional `GH_TOKEN` fallback). Never logged, passed via CLI arguments, or persisted in output files.

## 2. Contribution Window & Active Days (365 Completed UTC Days)

For a UTC reference date `D`:
- `from_date`: `D - 365` days at `00:00:00Z` (inclusive)
- `through_date`: `D - 1` day at `23:59:59Z` (inclusive)
- Exact count: **365** calendar dates (including leap days).
- Incomplete current-day data (`D`) is excluded.

Metric definitions:
- **`contribution_total`:** sum of GitHub-reported daily counts across the exact 365 completed UTC dates.
- **`active_days` (Phase H2):** count of unique dates within the exact 365 completed UTC window where contribution count is strictly greater than `0`. Derived directly from validated `daily_contributions`; displayed on `stats.svg` in place of `Stars received` (legacy `stars_received` remains in normalized JSON for backward compatibility).
- **Label guidance:** "GitHub-reported contributions — last 365 completed UTC days" (not "public-only commits" or "all-time commits").
- Standard week-boundary padding days outside `[from_date, through_date]` are validated against the raw total and excluded from the scoped sum. Missing/duplicate dates, negative counts, booleans, or unexplained total mismatches fail closed.

## 3. Repository Cohort & Recent Development (Schema v2)

Aggregate repository and language cohort:
- **Included:** owner-owned, `PUBLIC`, non-fork repositories (including archived public non-fork repos as historical work).
- **Excluded:** forks, collaborators'/other users' repos, private/internal repos, and the profile repository itself (`osctoss/osctoss`).
- **`repository_count`:** count of repos in this cohort.
- **`stars_received`:** retained in normalized JSON for compatibility (no longer displayed on `stats.svg`).

**Recent Development Activity (`recent_development` — schema v2):**
- Lists up to **3** most recently pushed eligible repositories as native Markdown (ordered descending by UTC `pushedAt`, tie-break by casefolded name then exact name).
- **Excludes** forks, the profile repository, **archived repositories** (recent development only), and null `pushedAt` timestamps.
- Persists only validated repo name, canonical UTC `pushed_at`, and optional `primary_language`; URLs are constructed strictly as `https://github.com/<login>/<name>`.
- A repository push reflects repository activity, not necessarily a personal authored commit.
- Schema v1 snapshots remain valid for `stats.svg` / `Active Days`, while `scripts/generate_recent.py` fails clearly on v1 input until refreshed to v2.

## 4. Language Distribution

- Normalized data retains both complete cursor-paginated per-repo byte counts (`by_bytes`) and unique repository presence counts (`by_repository`).
- **Public visualization (`languages.svg` — LANGUAGES ACROSS PROJECTS):** ranks all detected languages/file types strictly by `by_repository` descending (`(-repository_count, name.lower(), name)`), top 8 rows, bar fraction `repository_count / repository_scope.repository_count`. Counts overlap across repos; no summed `Other` bar and no byte-share headline (code bytes are retained internally in normalized data).
- Repos with zero detected languages are valid and contribute `0` bytes.
- No proficiency scores, rankings, or individual repo names/URLs/descriptions are stored in the normalized dataset.

## 5. Error & Retry Policy

- Timeout: `20 s` per request; up to `3` attempts for transient network errors, timeouts, or HTTP `5xx`.
- Rate limits (HTTP `429` or `403` with `X-RateLimit-Remaining: 0` / `Retry-After`): retried only if `Retry-After` fits within `30 s` and attempts remain.
- Non-retryable (fail immediately): missing token, HTTP `401`, ordinary HTTP `403`, GraphQL `errors` (even inside HTTP `200`), null user, malformed JSON, pagination mismatch, or privacy/visibility violation.
- Errors never print tokens, request headers, or raw response bodies.

## 6. CLI Usage

```powershell
# Offline validation of a normalized JSON file
python -m scripts.github_api --validate-file path/to/file.json

# Live read-only fetch (requires GITHUB_TOKEN in owner's environment)
python -m scripts.github_api --login osctoss --output .preview/github-data.json
```

Protected repository paths (`README.md`, `PROJECT.md`, `CREDITS.md`, `assets/source/`, `assets/generated/`, `config/`, `.github/`) are explicitly refused as output destinations.

## 7. Pending Owner Review & Live Verification

- Live API call against `api.github.com/graphql` has not yet been executed (no `GITHUB_TOKEN` present in this environment).
- Confirm whether the proposed repository cohort (public non-fork owner-owned, excluding `osctoss/osctoss`, including archived) matches your preference before Phase 05 rendering.
- Built-in GitHub Actions `GITHUB_TOKEN` access to contribution calendars will be verified during Phase 07.
