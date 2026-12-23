# Operations & Automation Guide (Phase 07)

This guide covers local operation, safe GitHub Actions activation, daily refresh monitoring, troubleshooting, and release housekeeping for `osctoss/osctoss`.

## 1. Workflows & Schedule

| Workflow | Triggers | Permissions | Purpose |
|---|---|---|---|
| [validate.yml](../.github/workflows/validate.yml) | `pull_request`, `workflow_dispatch` | `contents: read` | Offline unit tests, strict asset/config validation, and `git diff --check`. Zero API calls or secrets. |
| [update-profile.yml](../.github/workflows/update-profile.yml) | `schedule` (`17 0 * * *` UTC / **05:47 IST**), `workflow_dispatch` (`publish` boolean, default `false`) | Workflow `{}`; `dry-run` `contents: read`; `refresh` `contents: write` | Fetches normalized public GitHub data, renders and validates the three dynamic SVGs, and commits only changed allowlisted files when gated on. |

Notes:
- GitHub Actions cron runs in UTC on a best-effort basis and may be delayed.
- GitHub automatically disables scheduled workflows after 60 days of repository inactivity; re-enable from **Actions → Update Profile Stats → Enable workflow**.
- The refresh workflow intentionally has **no `push` trigger**.

## 2. Publication Gate (`PROFILE_REFRESH_ENABLED`)

Automated publishing is gated by the non-secret repository Actions variable **`PROFILE_REFRESH_ENABLED`**:
- **Unset / anything other than `true`:** scheduled refreshes skip; manual `publish=true` runs the `gate-disabled` notice job; manual dry-run (`publish=false`) still runs read-only.
- **Set to `true`:** scheduled and manual `publish=true` runs may commit modified dynamic SVGs on the default branch of `osctoss/osctoss`.
- **Disable instantly:** delete `PROFILE_REFRESH_ENABLED` or set it to `false` in **Settings → Secrets and variables → Actions → Variables** (no code change required).

## 3. First-Run Activation Checklist (Phase 08 — Do Not Run Until Released)

1. Complete Phase 08 release audit and merge approved files to the default branch with `PROFILE_REFRESH_ENABLED` **unset**.
2. Pin `actions/checkout` and `actions/setup-python` to verified full-length commit SHAs before final release.
3. Run **Actions → Update Profile Stats → Run workflow** with `publish = false` (dry-run).
4. Compare the dry-run summary (`from_date`, `through_date`, `contribution_total`, `daily_digest_sha256`, `repository_count`, `stars_received`) against an owner local snapshot for the **exact same 365-day completed UTC window**.
5. Once parity is confirmed (including anonymized publicly visible private contribution counts), create repository variable `PROFILE_REFRESH_ENABLED=true`.
6. Trigger one manual run with `publish = true` and verify the bot commit touches only changed files inside `assets/generated/dynamic/`.

## 4. Local Commands

```powershell
# Offline tests and strict validation
python -m unittest discover -s tests -v
python -m scripts.validate --strict-assets
git diff --check

# Live read-only snapshot (owner sets temporary GITHUB_TOKEN, then removes it)
python -m scripts.github_api --login osctoss --output .preview/github-data.json
python -m scripts.github_api --validate-file .preview/github-data.json
python -m scripts.publish_guard --summarize-snapshot .preview/github-data.json
python -m scripts.generate_stats --input .preview/github-data.json --publish
```

Never paste tokens into chat, files, logs, or commit messages.

## 5. Failure Recovery & Safety Guarantees

- **Strict allowlist:** `scripts/publish_guard.py` permits commits **only** for:
  - Modified regular files in:
    - `assets/generated/dynamic/stats.svg`
    - `assets/generated/dynamic/contributions.svg`
    - `assets/generated/dynamic/languages.svg`
  - `README.md` **only** when `--snapshot <v2.json>` is supplied AND the sole change is strictly inside the unique `<!-- RECENT_DEVELOPMENT:START -->` / `<!-- RECENT_DEVELOPMENT:END -->` markers matching the canonical renderer output byte-for-byte.
- Deletions, renames, copies, symlinks, mode changes, untracked files, or edits to `README.md`, portraits, `identity.svg`, fonts, configs, docs, or workflows abort publishing.
- **No-change runs:** deterministic identical SVG bytes skip commit/push cleanly.
- **Push rejection / concurrent edit:** no force-push or auto-merge; rerun the workflow against the latest default branch.
- **API / validation failure:** leaves the previously committed SVGs intact on GitHub.

## 6. Pending Phase 08 Release Housekeeping

Do **not** commit local scratch/duplicate items:
- `.preview/` (ignored)
- Root duplicate `Osctoss.svg` (canonical copy is `assets/source/portrait.svg`)
- Full `assets/JetBrainsMono-2.304/` archive (keep minimal subsets + `OFL.txt` + `AUTHORS.txt` in `assets/fonts/`)
- Local `PROJECT.md` / phase prompt markdown files (unless explicitly desired)
