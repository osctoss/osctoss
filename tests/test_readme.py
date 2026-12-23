"""Offline validation tests for the Profile v1.1 root README.md."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from scripts.update_readme import END_MARKER, START_MARKER, split_readme_markers

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"


class TestReadmeComposition(unittest.TestCase):
    def setUp(self) -> None:
        self.content = README.read_text(encoding="utf-8")

    def test_required_headings_in_order(self) -> None:
        headings = re.findall(r"^##\s+(.+)$", self.content, flags=re.MULTILINE)
        self.assertEqual(
            headings,
            [
                "Activity",
                "About",
                "Engineering Philosophy",
                "Current Focus",
                "Selected Projects",
                "Technology Stack",
                "Recent Public Development",
                "How This Profile Works",
                "Links",
            ],
        )

    def test_relative_image_and_doc_paths_exist_case_sensitively(self) -> None:
        img_paths = re.findall(r'<img\s+[^>]*src="([^"]+)"', self.content)
        self.assertEqual(len(img_paths), 22)  # 2 hero + 1 phil + 15 badges + 3 dynamic + 1 arch
        for rel in img_paths + [
            "docs/architecture.md",
            "docs/metrics.md",
            "docs/operations.md",
            "CREDITS.md",
        ]:
            target = REPO_ROOT / rel
            self.assertTrue(target.is_file(), f"Missing path referenced in README: {rel}")
            self.assertIn(target.name, [p.name for p in target.parent.iterdir()])

    def test_single_bounded_recent_markers_present(self) -> None:
        raw = README.read_bytes()
        _prefix, body, _suffix, _eol = split_readme_markers(raw)
        self.assertEqual(self.content.count(START_MARKER), 1)
        self.assertEqual(self.content.count(END_MARKER), 1)
        self.assertTrue(len(body.decode("utf-8").strip()) > 0)

    def test_exact_identity_and_all_five_curated_projects(self) -> None:
        for expected in (
            "Manish Patel",
            "Osctoss",
            "Rather None Than One",
            "Portfolio AI Assistant",
            "Raja Mega Mart",
            "SmartAir",
            "Lumora",
            "Smart Mess Mobile Application",
            "https://osctoss.vercel.app/",
            "https://www.rajamegamart.com/",
            "https://github.com/osctoss/SmartAir",
            "https://lumora-web-ivory.vercel.app",
            "https://github.com/osctoss/smart_mess_app",
        ):
            self.assertIn(expected, self.content)

    def test_no_forbidden_content_stale_counts_or_external_widgets(self) -> None:
        lower = self.content.lower()
        for forbidden in (
            "filmmaker",
            "filmmaking",
            "filmography",
            "find a film",
            "youtube",
            "storytelling",
            "github-readme-stats",
            "streak-stats",
            "shields.io",
            "visitor counter",
        ):
            self.assertNotIn(forbidden, lower, f"Forbidden term in README: {forbidden!r}")

        for stale_num in ("417", "211", "421", "71.8%", ">64<"):
            self.assertNotIn(stale_num, self.content)


if __name__ == "__main__":
    unittest.main()
