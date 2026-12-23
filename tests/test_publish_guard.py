"""Offline unit tests for Phase 07 publish guard and workflow safety invariants."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from scripts.publish_guard import (
    ALLOWED_DYNAMIC_PATHS,
    PublishGuardError,
    check_staged_allowlist,
    check_worktree_allowlist,
    summarize_snapshot,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATE_YML = REPO_ROOT / ".github" / "workflows" / "validate.yml"
UPDATE_YML = REPO_ROOT / ".github" / "workflows" / "update-profile.yml"


def _init_temp_repo(root: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
    for rel in ALLOWED_DYNAMIC_PATHS:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<svg/>", encoding="utf-8")
    (root / "README.md").write_text("# Test\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)


class TestPublishGuard(unittest.TestCase):
    def test_clean_repo_reports_no_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_temp_repo(root)
            self.assertEqual(check_worktree_allowlist(root), [])
            self.assertEqual(check_staged_allowlist(root), [])

    def test_allowed_dynamic_svg_change_passes_worktree_and_staged_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_temp_repo(root)
            (root / "assets/generated/dynamic/stats.svg").write_text("<svg>new</svg>", encoding="utf-8")
            self.assertEqual(check_worktree_allowlist(root), ["assets/generated/dynamic/stats.svg"])
            subprocess.run(
                ["git", "add", "--", "assets/generated/dynamic/stats.svg"],
                cwd=str(root),
                check=True,
                capture_output=True,
            )
            self.assertEqual(check_staged_allowlist(root), ["assets/generated/dynamic/stats.svg"])

    def test_readme_modification_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_temp_repo(root)
            (root / "README.md").write_text("# Modified\n", encoding="utf-8")
            with self.assertRaises(PublishGuardError):
                check_worktree_allowlist(root)

    def test_untracked_file_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_temp_repo(root)
            (root / "rogue.txt").write_text("oops", encoding="utf-8")
            with self.assertRaises(PublishGuardError):
                check_worktree_allowlist(root)

    def test_deletion_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_temp_repo(root)
            (root / "assets/generated/dynamic/stats.svg").unlink()
            with self.assertRaises(PublishGuardError):
                check_worktree_allowlist(root)

    def test_summarize_snapshot_is_safe_and_deterministic(self) -> None:
        start = date(2025, 12, 23)
        daily = [
            {"date": (start + timedelta(days=i)).isoformat(), "count": 1 if i == 0 else 0}
            for i in range(365)
        ]
        payload = {
            "schema_version": 1,
            "login": "osctoss",
            "contribution_window": {
                "from_date": start.isoformat(),
                "through_date": (start + timedelta(days=364)).isoformat(),
                "timezone": "UTC",
                "days": 365,
                "contribution_total": 1,
                "daily_contributions": daily,
            },
            "repository_scope": {
                "owner_owned": True,
                "visibility": "PUBLIC",
                "include_forks": False,
                "include_archived": True,
                "exclude_profile_repository": True,
                "repository_count": 2,
                "stars_received": 0,
            },
            "languages": {
                "analyzed_repository_count": 2,
                "repositories_with_languages": 1,
                "total_bytes": 100,
                "by_bytes": [{"name": "Python", "bytes": 100}],
                "by_repository": [{"name": "Python", "repository_count": 1}],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / "snap.json"
            snap.write_text(json.dumps(payload), encoding="utf-8")
            s1 = summarize_snapshot(snap)
            s2 = summarize_snapshot(snap)
            self.assertEqual(s1, s2)
            self.assertNotIn("daily_contributions", s1)
            self.assertEqual(len(s1["daily_digest_sha256"]), 64)


class TestWorkflowSafety(unittest.TestCase):
    def test_validate_workflow_is_read_only_and_safe(self) -> None:
        text = VALIDATE_YML.read_text(encoding="utf-8")
        self.assertIn("contents: read", text)
        self.assertIn("persist-credentials: false", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("contents: write", text)
        self.assertNotIn("GITHUB_TOKEN", text)

    def test_update_workflow_has_gate_no_push_trigger_and_explicit_allowlist(self) -> None:
        text = UPDATE_YML.read_text(encoding="utf-8")
        self.assertIn('cron: "17 0 * * *"', text)
        self.assertNotIn("\n  push:", text)
        self.assertNotIn("pull_request_target", text)
        self.assertIn("PROFILE_REFRESH_ENABLED == 'true'", text)
        self.assertIn("github.repository == 'osctoss/osctoss'", text)
        self.assertIn("github.event.repository.default_branch", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("github-actions[bot]", text)
        self.assertIn("git add --", text)
        self.assertNotIn("git add .", text)
        self.assertNotIn("git add -A", text)
        self.assertNotIn("--force", text)


if __name__ == "__main__":
    unittest.main()
