# Architecture

This document summarizes the target architecture for the self-generating GitHub profile repository (`osctoss/osctoss`). Full requirements and phase gates live in [PROJECT.md](../PROJECT.md).

## Pipelines

Two independent pipelines keep static artwork decoupled from automated GitHub data updates:

1. **Static pipeline (manual / local on approved changes)**
   - Inputs: `assets/source/portrait.svg`, `config/*.json`, and optional local subsetted fonts with licenses.
   - Outputs (later phases): `assets/generated/static/` (`portrait-animated.svg`, `identity.svg`).
   - Committed deliberately after visual review.
2. **Dynamic pipeline (scheduled / manual workflow in Phase 07)**
   - Inputs: GitHub GraphQL/REST API via `GITHUB_TOKEN` (no raw responses persisted).
   - Process: fetch, normalize, validate public-safe metrics, render SVGs in staging, validate, and publish only changed valid outputs.
   - Outputs (later phases): `assets/generated/dynamic/` (`contributions.svg`, `stats.svg`, `languages.svg`).
   - Failure leaves previously published assets intact.

The public `README.md` only references locally committed assets—no externally hosted widgets, CDNs, or runtime backends.

## Asset Ownership

| Path | Ownership | Purpose |
|---|---|---|
| `assets/source/portrait.svg` | Owner-supplied, immutable | Exact four-tone vector portrait copy (never edited in place). |
| `config/` | Human-curated | Public-safe identity, locked portrait tokens, draft projects and skills. |
| `assets/generated/static/` | Static generator scripts (Phase 02–03) | Derived animated portrait and identity graphics. |
| `assets/generated/dynamic/` | Automation workflow (Phase 05–07) | Regenerated GitHub activity and stats visualizations. |
| `README.md` | Human-authored (Phase 06) | Public profile layout; untouched in Phase 01. |
| `.preview/` | Local ignored scratch | Temporary local rendering previews. |

## Tech Stack and Conventions

- **Runtime:** Python 3.11+ standard library only (`json`, `pathlib`, `xml.etree.ElementTree`, `hashlib`, `unittest`, and later `urllib.request`, `datetime`). Verified locally with Python 3.13.3.
- **No external dependencies:** No Node/JS runtime, build framework, database, or AI inference.
- **Security:** No tokens or secrets in the repository; all SVGs must be standalone valid XML without `<script>`, event handlers, `<foreignObject>`, or external network references.
- **Determinism:** Identical inputs yield identical bytes; no volatile timestamps.

## Commands (Phase 01–02)

Run from repository root:

```powershell
python --version
python -m scripts.generate_portrait
python -m scripts.generate_identity
python -m scripts.generate_h1
python -m scripts.github_api --login osctoss --output .preview/github-data.json
python -m scripts.generate_stats --input .preview/github-data.json --publish
python -m scripts.generate_recent --input .preview/github-data.json --output .preview/recent-development.md
python -m scripts.update_readme --input .preview/github-data.json
python -m scripts.validate
python -m scripts.validate --strict-assets
python -m unittest discover -s tests -v
```

`scripts/generate_portrait.py` and `scripts/generate_identity.py` support optional `--root <dir>` and `--output <path>` flags for test fixtures. Both write atomically only when output bytes change.

`scripts/github_api.py` and `scripts/github_data.py` provide the offline-testable GitHub GraphQL client and normalization pipeline (see [metrics.md](metrics.md)). `scripts/generate_stats.py` stages and validates all three dynamic SVGs before publishing to `assets/generated/dynamic/`. No API calls run during unit tests or static validation.

## Phase Boundaries

- **Phase 01 (complete):** Repository audit, foundation configs, immutable source portrait copy, validator, unit tests, architecture/design docs, credits, and `.gitignore` updates.
- **Phase 02 (complete):** Standalone deterministic 5-second, 64-row right-to-left terminal-style portrait animation (`assets/generated/static/portrait-animated.svg`).
- **Phase 03 (complete):** Standalone deterministic 5-second left-to-right animated identity panel (`assets/generated/static/identity.svg`) with embedded JetBrains Mono 2.304 subsets.
- **Phase 04 (complete):** Standard-library GitHub GraphQL client, pagination, privacy-safe normalization, schema validation, and offline unit tests.
- **Phase 05 (complete):** Deterministic dynamic SVG generators (`stats.svg`, `contributions.svg`, `languages.svg`), staged validation, Basic Latin font subsets, offline tests, and local visual preview.
- **Phase 06 (complete):** Complete engineering-focused root `README.md` composition using approved hero, dynamic SVGs, curated `ENGINEER_MODE.md` projects/skills, and local rendering preview.
- **Phase 07 (current):** GitHub Actions workflows (`validate.yml`, `update-profile.yml`), strict `publish_guard.py` allowlist helper, operations documentation, and final owner-approved `About` copy.
- **Not in Phase 07:** Remote deployment, enabling `PROFILE_REFRESH_ENABLED`, PAT creation, or Phase 08 release cleanup.
