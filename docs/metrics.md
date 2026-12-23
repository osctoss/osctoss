# GitHub Data & Metric Definitions (Phase 04)

This document defines the exact API scope, metric semantics, normalized schema, and resilience rules implemented in [scripts/github_api.py](../scripts/github_api.py) and [scripts/github_data.py](../scripts/github_data.py).

## 1. Account & Endpoint

- **Endpoint:** `https://api.github.com/graphql` (fixed, HTTPS-only, redirects refused).
- **Target login:** `osctoss` (passed via `--login`; returned login verified case-insensitively).
- **Authentication:** `GITHUB_TOKEN` environment variable (optional `GH_TOKEN` fallback). Never logged, passed via CLI arguments, or persisted in output files.

## 2. Contribution Window (365 Completed UTC Days)

For a UTC reference date `D`:
- `from_date`: `D - 365` days at `00:00:00Z` (inclusive)
- `through_date`: `D - 1` day at `23:59:59Z` (inclusive)
- Exact count: **365** calendar dates (including leap days).
- Incomplete current-day data (`D`) is excluded.

Metric definition:
- **`contribution_total`:** sum of GitHub-reported daily counts across the exact 365 completed UTC dates.
- **Label guidance:** "GitHub-reported contributions — last 365 completed UTC days" (not "public-only commits" or "all-time commits").
- Standard week-boundary padding days outside `[from_date, through_date]` are validated against the raw total and excluded from the scoped sum. Missing/duplicate dates, negative counts, booleans, or unexplained total mismatches fail closed.

## 3. Repository Cohort & Stars Scope

To keep metrics accurate and prevent profile infrastructure from distorting language mix:
- **Included:** owner-owned, `PUBLIC`, non-fork repositories (including archived public non-fork repos as historical work).
- **Excluded:** forks, collaborators'/other users' repos, private/internal repos, and the profile repository itself (`osctoss/osctoss`).
- **`repository_count`:** count of repos in this cohort.
- **`stars_received`:** sum of stars received on cohort repos (not stars awarded by the user).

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
