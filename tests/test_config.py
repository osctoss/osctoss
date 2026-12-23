"""Unit tests for Phase 01 configuration files."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from scripts.validate import (
    ValidationReport,
    validate_profile,
    validate_projects,
    validate_skills,
    validate_theme,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"


class TestConfigFiles(unittest.TestCase):
    def test_profile_config_valid_and_exact_identity(self) -> None:
        report = ValidationReport()
        data = validate_profile(CONFIG_DIR / "profile.json", report)
        self.assertTrue(report.ok, report.errors)
        self.assertIsNotNone(data)
        assert data is not None
        self.assertEqual(data["owner"]["primary_name"], "Manish Patel")
        self.assertEqual(data["owner"]["secondary_name"], "Osctoss")
        self.assertEqual(data["owner"]["tagline"], "Rather None Than One")
        self.assertFalse(data["education"]["display"])

    def test_theme_config_locks_portrait_palette(self) -> None:
        report = ValidationReport()
        data = validate_theme(CONFIG_DIR / "theme.json", report)
        self.assertTrue(report.ok, report.errors)
        assert data is not None
        self.assertTrue(data["portrait"]["locked"])
        self.assertEqual(
            data["portrait"]["draw_order"],
            ["#181818", "#505050", "#A0A0A0", "#E8E8E8"],
        )
        self.assertTrue(data["typography"]["font_bundled"])

    def test_projects_config_valid_and_curated(self) -> None:
        report = ValidationReport()
        data = validate_projects(CONFIG_DIR / "projects.json", report)
        self.assertTrue(report.ok, report.errors)
        assert data is not None
        self.assertEqual(len(data["projects"]), 5)
        for project in data["projects"]:
            self.assertTrue(project["url_verified"])
            self.assertTrue(project["url"].startswith("https://"))

    def test_skills_config_valid_no_scores(self) -> None:
        report = ValidationReport()
        data = validate_skills(CONFIG_DIR / "skills.json", report)
        self.assertTrue(report.ok, report.errors)
        assert data is not None
        self.assertEqual(len(data["categories"]), 4)
        for cat in data["categories"]:
            self.assertTrue(len(cat["items"]) > 0)

    def test_no_filmmaking_content_in_configs(self) -> None:
        forbidden = ("filmmaker", "filmmaking", "filmography", "youtube")
        for name in ("profile.json", "theme.json", "projects.json", "skills.json"):
            content = (CONFIG_DIR / name).read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, content, f"Found {term!r} in {name}")


if __name__ == "__main__":
    unittest.main()
