"""Offline unit tests for the Phase 02 terminal-style 64-row right-to-left portrait write."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from scripts.generate_portrait import (
    ANIMATION_DURATION_SECONDS,
    ROW_COUNT,
    ROW_DURATION_SECONDS,
    build_animated_portrait_svg,
    generate_portrait,
)
from scripts.validate import (
    ValidationReport,
    validate_animated_portrait,
    validate_portrait,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_PORTRAIT = REPO_ROOT / "assets" / "source" / "portrait.svg"
ANIMATED_PORTRAIT = REPO_ROOT / "assets" / "generated" / "static" / "portrait-animated.svg"
EXPECTED_SOURCE_SHA256 = "15835a401c93835403446233c98305576cdaed9aee640be46948931ddc3ed349"


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


class TestPortraitAnimation(unittest.TestCase):
    def test_source_hash_and_geometry_intact(self) -> None:
        raw = SOURCE_PORTRAIT.read_bytes()
        self.assertEqual(len(raw), 67195)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_SOURCE_SHA256)
        report = ValidationReport()
        validate_portrait(SOURCE_PORTRAIT, report, strict_assets=True)
        self.assertTrue(report.ok, report.errors)

    def test_generated_animated_portrait_valid(self) -> None:
        report = ValidationReport()
        summary = validate_animated_portrait(
            ANIMATED_PORTRAIT, SOURCE_PORTRAIT, report, strict_assets=True
        )
        self.assertTrue(report.ok, report.errors)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["animate_count"], 3)

    def test_single_canonical_geometry_definition_matches_source(self) -> None:
        src_root = ET.fromstring(SOURCE_PORTRAIT.read_bytes())
        anim_root = ET.fromstring(ANIMATED_PORTRAIT.read_bytes())
        src_paths = list(src_root)
        all_anim_paths = [e for e in anim_root.iter() if _local(e.tag) == "path"]

        self.assertEqual(len(all_anim_paths), 4)
        base_paths = [c for c in list(anim_root) if _local(c.tag) == "path"]
        defs_el = next(c for c in list(anim_root) if _local(c.tag) == "defs")
        ordered_anim_paths = base_paths + [c for c in list(defs_el) if _local(c.tag) == "path"]
        self.assertEqual(len(ordered_anim_paths), 4)

        for src_p, anim_p in zip(src_paths, ordered_anim_paths):
            self.assertEqual(src_p.attrib.get("fill"), anim_p.attrib.get("fill"))
            self.assertEqual(src_p.attrib.get("fill-rule"), anim_p.attrib.get("fill-rule"))
            self.assertEqual(src_p.attrib.get("d"), anim_p.attrib.get("d"))

    def test_terminal_mask_direction_timing_and_fallback(self) -> None:
        self.assertEqual(ANIMATION_DURATION_SECONDS, Decimal("5"))
        self.assertEqual(ROW_COUNT, 64)
        self.assertEqual(ROW_DURATION_SECONDS, Decimal("0.078125"))

        root = ET.fromstring(ANIMATED_PORTRAIT.read_bytes())
        defs_el = next(c for c in list(root) if _local(c.tag) == "defs")
        mask_el = next(c for c in list(defs_el) if _local(c.tag) == "mask")
        rects = [c for c in list(mask_el) if _local(c.tag) == "rect"]
        self.assertEqual(len(rects), 2)

        done_rect, active_rect = rects
        # Static SMIL-unaware defaults: completed=full H, active outside canvas (y=H).
        self.assertEqual(done_rect.attrib.get("height"), "1402")
        self.assertEqual(active_rect.attrib.get("x"), "0")
        self.assertEqual(active_rect.attrib.get("y"), "1402")
        self.assertEqual(Decimal(active_rect.attrib["height"]), Decimal("21.90625"))

        done_anim = list(done_rect)[0]
        self.assertEqual(done_anim.attrib.get("attributeName"), "height")
        self.assertEqual(done_anim.attrib.get("dur"), "5s")
        self.assertEqual(done_anim.attrib.get("calcMode"), "discrete")
        self.assertEqual(done_anim.attrib.get("repeatCount"), "1")
        self.assertEqual(done_anim.attrib.get("fill"), "freeze")
        boundaries = [Decimal(v) for v in done_anim.attrib["values"].split(";")]
        self.assertEqual(len(boundaries), 65)
        self.assertEqual(boundaries[0], Decimal("0"))
        self.assertEqual(boundaries[16], Decimal("350.5"))
        self.assertEqual(boundaries[32], Decimal("701"))
        self.assertEqual(boundaries[48], Decimal("1051.5"))
        self.assertEqual(boundaries[64], Decimal("1402"))

        active_anims = {a.attrib.get("attributeName"): a for a in list(active_rect)}
        self.assertEqual(set(active_anims.keys()), {"y", "x"})
        # Right-to-left horizontal sweep per row, exactly 64 cycles (5.000s total).
        xa = active_anims["x"]
        self.assertEqual(xa.attrib.get("from"), "1122")
        self.assertEqual(xa.attrib.get("to"), "0")
        self.assertEqual(xa.attrib.get("dur"), "0.078125s")
        self.assertEqual(xa.attrib.get("repeatCount"), "64")
        self.assertEqual(xa.attrib.get("fill"), "freeze")

        groups = {c.attrib.get("class"): c for c in list(root) if _local(c.tag) == "g"}
        self.assertEqual(groups["portrait-animated"].attrib.get("mask"), "url(#reveal-mask)")
        self.assertNotIn("mask", groups["portrait-static"].attrib)

    def test_generation_is_deterministic_and_leaves_source_unchanged(self) -> None:
        source_bytes = SOURCE_PORTRAIT.read_bytes()
        self.assertEqual(
            build_animated_portrait_svg(source_bytes),
            build_animated_portrait_svg(source_bytes),
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "portrait-animated.svg"
            changed_first, bytes_first = generate_portrait(SOURCE_PORTRAIT, out)
            changed_second, bytes_second = generate_portrait(SOURCE_PORTRAIT, out)
            self.assertTrue(changed_first)
            self.assertFalse(changed_second)
            self.assertEqual(bytes_first, bytes_second)
            self.assertEqual(out.read_bytes(), ANIMATED_PORTRAIT.read_bytes())

    def test_failed_source_preserves_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_source = Path(tmp) / "bad-source.svg"
            bad_source.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
            out = Path(tmp) / "portrait-animated.svg"
            sentinel = b"<!-- keep-existing -->"
            out.write_bytes(sentinel)
            with self.assertRaises(ValueError):
                generate_portrait(bad_source, out)
            self.assertEqual(out.read_bytes(), sentinel)

    def test_validator_rejects_broken_mask_ref_and_external_css(self) -> None:
        tampered = ANIMATED_PORTRAIT.read_text(encoding="utf-8").replace(
            'mask="url(#reveal-mask)"', 'mask="url(#missing-mask)"', 1
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.svg"
            path.write_text(tampered, encoding="utf-8")
            report = ValidationReport()
            validate_animated_portrait(path, SOURCE_PORTRAIT, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("unresolved local reference '#missing-mask'", "\n".join(report.errors))

        external = ANIMATED_PORTRAIT.read_text(encoding="utf-8").replace(
            ".portrait-static{display:none}",
            "@import url(https://example.com/x.css);",
            1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "external.svg"
            path.write_text(external, encoding="utf-8")
            report = ValidationReport()
            validate_animated_portrait(path, SOURCE_PORTRAIT, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("forbidden token '@import'", "\n".join(report.errors))

    def test_source_validator_still_rejects_smil_and_mask(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "animated-as-source.svg"
            path.write_bytes(ANIMATED_PORTRAIT.read_bytes())
            report = ValidationReport()
            validate_portrait(path, report, strict_assets=True)
            self.assertFalse(report.ok)
            self.assertIn("forbidden element <style>", "\n".join(report.errors))


if __name__ == "__main__":
    unittest.main()
