"""Standard-library publish guard and safe summary helper for Phase 07 workflows.

Enforces that automated refresh commits may only modify the three allowlisted
dynamic SVG files—never deletions, renames, symlinks, mode changes, untracked
files, static hero assets, README, configs, or workflows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.github_data import validate_normalized_data

ALLOWED_DYNAMIC_PATHS: tuple[str, ...] = (
    "assets/generated/dynamic/stats.svg",
    "assets/generated/dynamic/contributions.svg",
    "assets/generated/dynamic/languages.svg",
)
ALLOWED_SET = frozenset(ALLOWED_DYNAMIC_PATHS)


class PublishGuardError(RuntimeError):
    """Raised when git status/diff violates the strict dynamic SVG allowlist."""


def _run_git(repo_root: Path, *args: str) -> bytes:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise PublishGuardError(f"git {' '.join(args)} failed: {err}")
    return proc.stdout


def check_worktree_allowlist(repo_root: Path) -> list[str]:
    """Return sorted list of modified allowlisted paths; raise on any disallowed change."""
    raw = _run_git(repo_root, "status", "--porcelain=v1", "-z", "-uall")
    if not raw:
        return []

    entries = [chunk.decode("utf-8") for chunk in raw.split(b"\x00") if chunk]
    modified_allowed: list[str] = []
    idx = 0
    while idx < len(entries):
        entry = entries[idx]
        idx += 1
        if len(entry) < 4:
            raise PublishGuardError(f"Unexpected git status entry: {entry!r}")
        xy = entry[:2]
        rel_path = entry[3:].replace("\\", "/")

        # Reject renames/copies (which carry a second NUL-terminated path).
        if "R" in xy or "C" in xy:
            raise PublishGuardError(f"Disallowed rename/copy detected: {rel_path}")
        if xy == "??":
            raise PublishGuardError(f"Disallowed untracked file detected: {rel_path}")
        if "D" in xy:
            raise PublishGuardError(f"Disallowed deletion detected: {rel_path}")
        if rel_path not in ALLOWED_SET:
            raise PublishGuardError(f"Change outside dynamic SVG allowlist: {rel_path} ({xy})")

        target = repo_root / rel_path
        if target.is_symlink() or not target.is_file():
            raise PublishGuardError(f"Allowlisted path must be a regular file: {rel_path}")

        modified_allowed.append(rel_path)

    return sorted(modified_allowed)


def check_staged_allowlist(repo_root: Path) -> list[str]:
    """Verify staged index contains only modified (M) allowlisted regular SVG files."""
    raw = _run_git(repo_root, "diff", "--cached", "--name-status", "-z")
    if not raw:
        return []

    tokens = [chunk.decode("utf-8") for chunk in raw.split(b"\x00") if chunk]
    staged: list[str] = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if status.startswith(("R", "C")):
            raise PublishGuardError(f"Disallowed staged rename/copy status: {status}")
        if idx >= len(tokens):
            raise PublishGuardError("Malformed git diff --cached output.")
        rel_path = tokens[idx].replace("\\", "/")
        idx += 1
        if status != "M":
            raise PublishGuardError(f"Disallowed staged status '{status}' for {rel_path}")
        if rel_path not in ALLOWED_SET:
            raise PublishGuardError(f"Disallowed staged path outside allowlist: {rel_path}")
        target = repo_root / rel_path
        if target.is_symlink() or not target.is_file():
            raise PublishGuardError(f"Staged path must be a regular file: {rel_path}")
        staged.append(rel_path)

    # Reject executable/mode changes on staged files.
    mode_raw = _run_git(repo_root, "diff", "--cached", "--summary")
    for line in mode_raw.decode("utf-8", errors="replace").splitlines():
        if "mode change" in line:
            raise PublishGuardError(f"Disallowed file mode change: {line.strip()}")

    return sorted(staged)


def summarize_snapshot(snapshot_path: Path) -> dict[str, Any]:
    """Return safe public aggregates plus deterministic digest of daily counts."""
    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    validate_normalized_data(payload)

    cw = payload["contribution_window"]
    rs = payload["repository_scope"]
    langs = payload["languages"]

    canonical_daily = ",".join(
        f"{item['date']}:{item['count']}" for item in cw["daily_contributions"]
    ).encode("utf-8")
    daily_digest = hashlib.sha256(canonical_daily).hexdigest()

    return {
        "login": payload["login"],
        "from_date": cw["from_date"],
        "through_date": cw["through_date"],
        "days": cw["days"],
        "contribution_total": cw["contribution_total"],
        "daily_digest_sha256": daily_digest,
        "repository_count": rs["repository_count"],
        "stars_received": rs["stars_received"],
        "language_count": len(langs["by_repository"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Strict allowlist publish guard and safe snapshot summarizer."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-allowlist", action="store_true")
    group.add_argument("--check-staged", action="store_true")
    group.add_argument("--summarize-snapshot", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.check_allowlist:
            changed = check_worktree_allowlist(args.root.resolve())
            if not changed:
                print("NO_CHANGES")
            else:
                for path in changed:
                    print(path)
            return 0
        if args.check_staged:
            staged = check_staged_allowlist(args.root.resolve())
            if not staged:
                print("NO_STAGED_CHANGES")
            else:
                for path in staged:
                    print(path)
            return 0
        if args.summarize_snapshot is not None:
            summary = summarize_snapshot(args.summarize_snapshot)
            print(json.dumps(summary, indent=2))
            return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
