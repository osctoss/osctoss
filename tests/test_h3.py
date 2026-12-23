"""Offline tests for Phase H3 bounded README marker replacement and guarded publishing."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from scripts.generate_recent import render_recent_development_markdown
from scripts.publish_guard import (
    ALLOWED_DYNAMIC_PATHS,
    PublishGuardError,
    check_staged_allowlist,
    check_worktree_allowlist,
)
from scripts.update_readme import (
    END_MARKER,
    START_MARKER,
    MarkerError,
    replace_recent_block,
    split_readme_markers,
    update_readme_file,
    verify_readme_bounded_change,
)


def _sample_v2_snapshot(repo_name: str = "demo_app") -> dict:
    start = date(2025, 12, 23)
    daily = [
        {"date": (start + timedelta(days=i)).isoformat(), "count": 1 if i == 0 else 0}
        for i in range(365)
    ]
    return {
        "schema_version": 2,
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
            "repository_count": 1,
            "stars_received": 0,
        },
        "languages": {
            "analyzed_repository_count": 1,
            "repositories_with_languages": 1,
            "total_bytes": 100,
            "by_bytes": [{"name": "Python", "bytes": 100}],
            "by_repository": [{"name": "Python", "repository_count": 1}],
        },
        "recent_development": {
            "owner_owned": True,
            "visibility": "PUBLIC",
            "include_forks": False,
            "include_archived": False,
            "exclude_profile_repository": True,
            "max_entries": 3,
            "entries": [
                {"name": repo_name, "pushed_at": "2026-12-22T00:00:00Z", "primary_language": "Python"}
            ],
        },
    }


def _init_marker_repo(root: Path, readme_text: str) -> None:
    subprocess.run(["git", "init"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
    for rel in ALLOWED_DYNAMIC_PATHS:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<svg/>", encoding="utf-8")
    (root / "README.md").write_bytes(readme_text.encode("utf-8"))
    subprocess.run(["git", "add", "."], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)


class TestBoundedMarkers(unittest.TestCase):
    def test_lf_and_crlf_preserve_surrounding_bytes(self) -> None:
        base_lf = f"# Title\n{START_MARKER}\nold\n{END_MARKER}\nFooter\n".encode("utf-8")
        out_lf = replace_recent_block(base_lf, "- [a](https://github.com/osctoss/a) \u00b7 2026-12-22\n")
        self.assertTrue(out_lf.startswith(f"# Title\n{START_MARKER}\n".encode("utf-8")))
        self.assertTrue(out_lf.endswith(f"{END_MARKER}\nFooter\n".encode("utf-8")))
        self.assertNotIn(b"\r\n", out_lf)

        base_crlf = base_lf.replace(b"\n", b"\r\n")
        out_crlf = replace_recent_block(base_crlf, "- [a](https://github.com/osctoss/a) \u00b7 2026-12-22\n")
        self.assertIn(b"\r\n", out_crlf)
        self.assertTrue(out_crlf.startswith(f"# Title\r\n{START_MARKER}\r\n".encode("utf-8")))
        self.assertTrue(out_crlf.endswith(f"{END_MARKER}\r\nFooter\r\n".encode("utf-8")))

    def test_rejects_missing_duplicate_reversed_and_midline_markers(self) -> None:
        for bad in (
            b"# No markers\n",
            f"{START_MARKER}\n{START_MARKER}\n{END_MARKER}\n".encode("utf-8"),
            f"{END_MARKER}\n{START_MARKER}\n".encode("utf-8"),
            f"text {START_MARKER}\n{END_MARKER}\n".encode("utf-8"),
        ):
            with self.assertRaises(MarkerError):
                split_readme_markers(bad)

    def test_verify_bounded_change_rejects_outside_edit_and_wrong_body(self) -> None:
        base = f"# Header\n{START_MARKER}\nold\n{END_MARKER}\nFooter\n".encode("utf-8")
        expected = "- [a](https://github.com/osctoss/a) \u00b7 2026-12-22\n"
        good = replace_recent_block(base, expected)
        verify_readme_bounded_change(base, good, expected)

        outside_edit = good.replace(b"# Header", b"# Header ")
        with self.assertRaises(MarkerError):
            verify_readme_bounded_change(base, outside_edit, expected)

        wrong_body = replace_recent_block(base, "- tampered\n")
        with self.assertRaises(MarkerError):
            verify_readme_bounded_change(base, wrong_body, expected)

    def test_update_readme_idempotent_on_second_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap = root / "v2.json"
            snap.write_text(json.dumps(_sample_v2_snapshot()), encoding="utf-8")
            readme = root / "README.md"
            readme.write_bytes(f"# H\n{START_MARKER}\nold\n{END_MARKER}\n".encode("utf-8"))
            self.assertTrue(update_readme_file(readme, snap))
            self.assertFalse(update_readme_file(readme, snap))


class TestBoundedPublishGuard(unittest.TestCase):
    def test_allows_exact_bounded_readme_change_and_blocks_outside_edit(self) -> None:
        base_readme = f"# Profile\n{START_MARKER}\nold\n{END_MARKER}\nEnd\n"
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as snap_tmp:
            root = Path(tmp)
            _init_marker_repo(root, base_readme)
            snap = Path(snap_tmp) / "v2.json"
            payload = _sample_v2_snapshot("new_repo")
            snap.write_text(json.dumps(payload), encoding="utf-8")

            # Without --snapshot, README.md must stay blocked.
            update_readme_file(root / "README.md", snap)
            with self.assertRaises(PublishGuardError):
                check_worktree_allowlist(root)

            # With --snapshot, exact bounded change is permitted in worktree & index.
            self.assertEqual(check_worktree_allowlist(root, snapshot_path=snap), ["README.md"])
            subprocess.run(["git", "add", "--", "README.md"], cwd=str(root), check=True, capture_output=True)
            self.assertEqual(check_staged_allowlist(root, snapshot_path=snap), ["README.md"])

            # Edit outside markers must be rejected even with --snapshot.
            corrupted = (root / "README.md").read_text(encoding="utf-8").replace("# Profile", "# Hacked")
            (root / "README.md").write_text(corrupted, encoding="utf-8")
            with self.assertRaises(PublishGuardError):
                check_worktree_allowlist(root, snapshot_path=snap)


if __name__ == "__main__":
    unittest.main()
