"""Unit tests for the Phase 01 validator script."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.validate import (
    ValidationReport,
    validate_portrait,
    validate_profile,
    validate_repository,
    validate_skills,
    validate_theme,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestValidator(unittest.TestCase):
    def test_repository_validates_strictly_with_supplied_portrait(self) -> None:
        report = validate_repository(REPO_ROOT, strict_assets=True)
        self.assertTrue(report.ok, report.errors)
        self.assertFalse(report.asset_pending)

    def test_missing_portrait_pending_in_non_strict_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "portrait.svg"
            report = ValidationReport()
            result = validate_portrait(missing, report, strict_assets=False)
            self.assertIsNone(result)
            self.assertTrue(report.ok)
            self.assertTrue(report.asset_pending)
            self.assertTrue(any("ASSET PENDING" in w for w in report.warnings))

    def test_missing_portrait_fails_in_strict_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "portrait.svg"
            report = ValidationReport()
            result = validate_portrait(missing, report, strict_assets=True)
            self.assertIsNone(result)
            self.assertFalse(report.ok)
            self.assertTrue(any("strict asset check failed" in e for e in report.errors))

    def test_portrait_rejects_script_and_wrong_dimensions(self) -> None:
        bad_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" '
            'viewBox="0 0 100 100"><script>alert(1)</script>'
            '<path fill="#000000" d="M0 0Z"/></svg>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "portrait.svg"
            path.write_text(bad_svg, encoding="utf-8")
            report = ValidationReport()
            validate_portrait(path, report, strict_assets=True)
            self.assertFalse(report.ok)
            joined = "\n".join(report.errors)
            self.assertIn("byte size mismatch", joined)
            self.assertIn("forbidden element <script>", joined)
            self.assertIn("exactly 4 direct child paths", joined)

    def test_profile_rejects_forbidden_terms_and_wrong_tagline(self) -> None:
        bad_profile = {
            "owner": {
                "primary_name": "Manish Patel",
                "secondary_name": "Osctoss",
                "tagline": "Wrong Tagline",
                "focus": "Filmmaking and engineering",
                "github_username": "osctoss",
                "repository": "osctoss/osctoss",
            },
            "portfolio_url": "http://insecure.example.com",
            "links": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            path.write_text(json.dumps(bad_profile), encoding="utf-8")
            report = ValidationReport()
            validate_profile(path, report)
            self.assertFalse(report.ok)
            joined = "\n".join(report.errors)
            self.assertIn("filmmaking", joined.lower())
            self.assertIn("owner.tagline", joined)
            self.assertIn("portfolio_url", joined)

    def test_theme_rejects_recolored_portrait_palette(self) -> None:
        bad_theme = {
            "portrait": {
                "palette": {
                    "base": "#000000",
                    "shadows": "#505050",
                    "midtones": "#A0A0A0",
                    "highlights": "#E8E8E8",
                },
                "draw_order": ["#000000", "#505050", "#A0A0A0", "#E8E8E8"],
                "display": {"desktop_width_px": 320, "desktop_height_px": 400},
            },
            "themes": {
                "dark": {"canvas": "#0D1117", "intensity": ["#21262D"]},
                "light": {"canvas": "#FFFFFF", "intensity": ["#EBEDF0"]},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            path.write_text(json.dumps(bad_theme), encoding="utf-8")
            report = ValidationReport()
            validate_theme(path, report)
            self.assertFalse(report.ok)
            self.assertIn("portrait.palette.base", "\n".join(report.errors))

    def test_skills_rejects_proficiency_scores(self) -> None:
        bad_skills = {
            "categories": [
                {"id": "ml", "label": "ML", "items": ["Python"], "proficiency": 90}
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "skills.json"
            path.write_text(json.dumps(bad_skills), encoding="utf-8")
            report = ValidationReport()
            validate_skills(path, report)
            self.assertFalse(report.ok)
            self.assertIn("numerical proficiency scores", "\n".join(report.errors))


if __name__ == "__main__":
    unittest.main()
