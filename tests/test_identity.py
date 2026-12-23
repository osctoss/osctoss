"""Offline unit tests for the Phase 03 animated engineering identity panel."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.generate_identity import build_identity_svg, generate_identity
from scripts.validate import ValidationReport, validate_identity

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"
IDENTITY_SVG = REPO_ROOT / "assets" / "generated" / "static" / "identity.svg"
SOURCE_PORTRAIT = REPO_ROOT / "assets" / "source" / "portrait.svg"
ANIMATED_PORTRAIT = REPO_ROOT / "assets" / "generated" / "static" / "portrait-animated.svg"

EXPECTED_SOURCE_SHA256 = "15835a401c93835403446233c98305576cdaed9aee640be46948931ddc3ed349"
EXPECTED_ANIMATED_SHA256 = "e2e9dfd542c432745a66d374f00e731aa3019ebe86181b98cd4c3b761af934e2"


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


class TestIdentityPanel(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = json.loads((CONFIG_DIR / "profile.json").read_text(encoding="utf-8"))
        self.theme = json.loads((CONFIG_DIR / "theme.json").read_text(encoding="utf-8"))

    def test_approved_portraits_untouched(self) -> None:
        src = SOURCE_PORTRAIT.read_bytes()
        anim = ANIMATED_PORTRAIT.read_bytes()
        self.assertEqual(len(src), 67195)
        self.assertEqual(hashlib.sha256(src).hexdigest(), EXPECTED_SOURCE_SHA256)
        self.assertEqual(len(anim), 70857)
        self.assertEqual(hashlib.sha256(anim).hexdigest(), EXPECTED_ANIMATED_SHA256)

    def test_generated_identity_valid_and_under_budget(self) -> None:
        report = ValidationReport()
        summary = validate_identity(IDENTITY_SVG, self.profile, report, strict_assets=True)
        self.assertTrue(report.ok, report.errors)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertLess(summary["bytes"], 25000)
        self.assertEqual(summary["lines"], 5)
        self.assertEqual(summary["animate_count"], 5)

    def test_exact_identity_copy_order_and_no_forbidden_content(self) -> None:
        root = ET.fromstring(IDENTITY_SVG.read_bytes())
        defs_el = next(c for c in list(root) if _local(c.tag) == "defs")
        texts = [e.text for e in list(defs_el) if _local(e.tag) == "text"]
        self.assertEqual(
            texts,
            [
                "Manish Patel",
                "Osctoss",
                "Computer Science",
                "AI \u00b7 Software Engineering",
                "Rather None Than One",
            ],
        )

    def test_clip_path_fallback_and_reduced_motion(self) -> None:
        root = ET.fromstring(IDENTITY_SVG.read_bytes())
        defs_el = next(c for c in list(root) if _local(c.tag) == "defs")
        clips = [e for e in list(defs_el) if _local(e.tag) == "clipPath"]
        self.assertEqual(len(clips), 5)
        for clip in clips:
            rect = list(clip)[0]
            # Default width must be fully open for SMIL-unaware fallback.
            self.assertGreater(int(rect.attrib["width"]), 350)
            anim = list(rect)[0]
            self.assertEqual(anim.attrib["attributeName"], "width")
            self.assertEqual(anim.attrib["dur"], "5s")
            self.assertEqual(anim.attrib["calcMode"], "discrete")
            self.assertEqual(anim.attrib["repeatCount"], "1")
            self.assertEqual(anim.attrib["fill"], "freeze")
            self.assertTrue(anim.attrib["values"].startswith("0;"))

        groups = {c.attrib.get("class"): c for c in list(root) if _local(c.tag) == "g"}
        self.assertEqual(len(list(groups["identity-animated"])), 5)
        self.assertEqual(len(list(groups["identity-static"])), 5)
        for use_el in list(groups["identity-static"]):
            self.assertNotIn("clip-path", use_el.attrib)

    def test_xml_special_characters_are_escaped(self) -> None:
        custom_profile = json.loads(json.dumps(self.profile))
        custom_profile["owner"]["tagline"] = 'Code <"Clean"> & Fast'
        raw = build_identity_svg(custom_profile, self.theme)
        root = ET.fromstring(raw)
        defs_el = next(c for c in list(root) if _local(c.tag) == "defs")
        texts = [e.text for e in list(defs_el) if _local(e.tag) == "text"]
        self.assertEqual(texts[-1], 'Code <"Clean"> & Fast')

    def test_generation_is_deterministic_and_failure_preserves_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "identity.svg"
            changed_first, bytes_first = generate_identity(REPO_ROOT, out)
            changed_second, bytes_second = generate_identity(REPO_ROOT, out)
            self.assertTrue(changed_first)
            self.assertFalse(changed_second)
            self.assertEqual(bytes_first, bytes_second)
            self.assertEqual(out.read_bytes(), IDENTITY_SVG.read_bytes())

            bad_root = Path(tmp) / "bad_repo"
            (bad_root / "config").mkdir(parents=True)
            sentinel = b"<!-- keep-valid -->"
            out.write_bytes(sentinel)
            with self.assertRaises(ValueError):
                generate_identity(bad_root, out)
            self.assertEqual(out.read_bytes(), sentinel)

    def test_validator_rejects_unresolved_clip_and_external_url(self) -> None:
        broken = IDENTITY_SVG.read_text(encoding="utf-8").replace(
            'clip-path="url(#clip-line-name)"',
            'clip-path="url(#missing-clip)"',
            1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.svg"
            path.write_text(broken, encoding="utf-8")
            report = ValidationReport()
            validate_identity(path, self.profile, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("unresolved local reference '#missing-clip'", "\n".join(report.errors))

        external = IDENTITY_SVG.read_text(encoding="utf-8").replace(
            ".identity-static{display:none}",
            "@import url(https://example.com/font.css);",
            1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "external.svg"
            path.write_text(external, encoding="utf-8")
            report = ValidationReport()
            validate_identity(path, self.profile, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("forbidden token '@import'", "\n".join(report.errors))


if __name__ == "__main__":
    unittest.main()
