"""Offline unit tests for Phase H1 static profile enhancement configs and SVGs."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.generate_h1 import (
    generate_h1_assets,
    render_badge_svg,
    render_engineering_philosophy_svg,
    render_profile_architecture_svg,
)
from scripts.validate import (
    ValidationReport,
    validate_dynamic_svg,
    validate_focus,
    validate_h1_svg,
    validate_stack,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "assets" / "generated" / "static"
DYNAMIC_DIR = REPO_ROOT / "assets" / "generated" / "dynamic"

IMMUTABLE_STATIC_HASHES = {
    "assets/source/portrait.svg": (67195, "15835a401c93835403446233c98305576cdaed9aee640be46948931ddc3ed349"),
    "assets/generated/static/portrait-animated.svg": (70857, "e2e9dfd542c432745a66d374f00e731aa3019ebe86181b98cd4c3b761af934e2"),
    "assets/generated/static/identity.svg": (10619, "26cc1579f588c2424959703a5afed18bce46dcdd03e4b2e99b748eb8a1e59868"),
}


class TestH1Enhancements(unittest.TestCase):
    def test_immutable_static_hero_svgs_unchanged_and_dynamic_svgs_valid(self) -> None:
        # Lock only static hero/source assets; dynamic SVGs refresh automatically.
        for rel, (expected_size, expected_sha) in IMMUTABLE_STATIC_HASHES.items():
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertEqual(len(raw), expected_size, rel)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected_sha, rel)

        for name in ("stats.svg", "contributions.svg", "languages.svg"):
            report = ValidationReport()
            validate_dynamic_svg(DYNAMIC_DIR / name, report, strict_assets=True)
            self.assertTrue(report.ok, report.errors)

    def test_focus_and_stack_configs_valid(self) -> None:
        report = ValidationReport()
        validate_focus(REPO_ROOT / "config" / "focus.json", report)
        validate_stack(REPO_ROOT / "config" / "stack.json", report)
        self.assertTrue(report.ok, report.errors)

    def test_philosophy_diagram_has_5_steps_feedback_and_oneshot_animation(self) -> None:
        raw = render_engineering_philosophy_svg()
        text = raw.decode("utf-8")
        for label in ("Problem", "System", "Architecture", "Implementation", "Evaluation", "continuous evaluation"):
            self.assertIn(label, text)
        self.assertIn('dur="1.8s"', text)
        self.assertIn('repeatCount="1"', text)
        self.assertIn('fill="freeze"', text)
        self.assertIn("prefers-reduced-motion", text)
        ET.fromstring(raw)

    def test_architecture_diagram_has_5_stages_and_is_static(self) -> None:
        raw = render_profile_architecture_svg()
        text = raw.decode("utf-8")
        for stage in ("GitHub", "Actions", "GraphQL", "Processing", "Generator", "README"):
            self.assertIn(stage, text)
        self.assertNotIn("<animate", text)
        ET.fromstring(raw)

    def test_badge_escaping_and_determinism(self) -> None:
        raw_text_only = render_badge_svg('C++ & <"Test">')
        ET.fromstring(raw_text_only)
        self.assertNotIn("<path", raw_text_only.decode("utf-8"))

        raw_with_icon = render_badge_svg("Python", "M0 0H24V24H0Z")
        ET.fromstring(raw_with_icon)
        self.assertIn('height="34"', raw_with_icon.decode("utf-8"))
        self.assertIn("<path", raw_with_icon.decode("utf-8"))

        badges_dir = STATIC_DIR / "badges"
        badge_files = sorted(badges_dir.glob("*.svg"))
        self.assertEqual(len(badge_files), 15)
        for bf in badge_files:
            content = bf.read_text(encoding="utf-8")
            self.assertIn('height="34"', content, bf.name)
            self.assertIn("<path", content, bf.name)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            r1 = generate_h1_assets(REPO_ROOT, out)
            r2 = generate_h1_assets(REPO_ROOT, out)
            self.assertEqual(len(r1), 17)
            self.assertTrue(all(status == "WROTE" for status, _sz, _h in r1.values()))
            self.assertTrue(all(status == "UNCHANGED" for status, _sz, _h in r2.values()))

    def test_h1_and_total_graphics_budgets(self) -> None:
        h1_bytes = (
            (STATIC_DIR / "engineering-philosophy.svg").stat().st_size
            + (STATIC_DIR / "profile-architecture.svg").stat().st_size
            + sum(p.stat().st_size for p in (STATIC_DIR / "badges").glob("*.svg"))
        )
        self.assertLessEqual(h1_bytes, 50_000, f"H1 graphics exceeded 50 KB: {h1_bytes}")

        total_rendered = (
            (STATIC_DIR / "portrait-animated.svg").stat().st_size
            + (STATIC_DIR / "identity.svg").stat().st_size
            + h1_bytes
            + sum(p.stat().st_size for p in DYNAMIC_DIR.glob("*.svg"))
        )
        self.assertLessEqual(total_rendered, 300_000, f"Total rendered exceeded 300 KB: {total_rendered}")


if __name__ == "__main__":
    unittest.main()
