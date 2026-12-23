"""Phase 01 foundation validator for configuration files and the approved source portrait."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SVG_NS = "http://www.w3.org/2000/svg"
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

EXPECTED_IDENTITY = {
    "primary_name": "Manish Patel",
    "secondary_name": "Osctoss",
    "tagline": "Rather None Than One",
    "github_username": "osctoss",
    "repository": "osctoss/osctoss",
}

EXPECTED_PORTRAIT = {
    "width": "1122",
    "height": "1402",
    "viewBox": "0 0 1122 1402",
    "bytes": 67195,
    "draw_order": ["#181818", "#505050", "#A0A0A0", "#E8E8E8"],
}

FORBIDDEN_TERMS = (
    "filmmaker",
    "filmmaking",
    "filmography",
    "storytelling",
    "youtube",
    "movie link",
)

FORBIDDEN_SVG_TAGS = {
    "script",
    "image",
    "foreignObject",
    "style",
    "iframe",
    "object",
    "embed",
    "audio",
    "video",
}

FORBIDDEN_SVG_ATTR_TOKENS = ("href", "xlink:href", "src")

ALLOWED_ANIMATED_SVG_TAGS = {
    "svg",
    "title",
    "desc",
    "style",
    "defs",
    "mask",
    "rect",
    "path",
    "g",
    "use",
    "animate",
}

EXPECTED_ANIMATED_LAYER_IDS = (
    "portrait-shadow",
    "portrait-midtone",
    "portrait-highlight",
)

EXPECTED_ROW_COUNT = 64
EXPECTED_TOTAL_DURATION = "5s"
EXPECTED_ROW_DURATION = "0.078125s"
LOCAL_URL_REF_RE = re.compile(r"^url\(#([A-Za-z0-9_.:-]+)\)$")

EXPECTED_IDENTITY_VIEWBOX = "0 0 440 400"
ALLOWED_IDENTITY_SVG_TAGS = {
    "svg",
    "title",
    "desc",
    "style",
    "defs",
    "clipPath",
    "rect",
    "line",
    "text",
    "g",
    "use",
    "animate",
}

ALLOWED_DYNAMIC_SVG_TAGS = {
    "svg",
    "title",
    "desc",
    "style",
    "rect",
    "line",
    "text",
}

ALLOWED_H1_SVG_TAGS = {
    "svg",
    "title",
    "desc",
    "style",
    "defs",
    "g",
    "rect",
    "line",
    "path",
    "polygon",
    "text",
    "use",
    "animate",
}

DYNAMIC_SVG_FILES = ("stats.svg", "contributions.svg", "languages.svg")

SAFE_FONT_DATA_URL_RE = re.compile(r"url\(data:font/(?:woff2?|woff);base64,[A-Za-z0-9+/=]+\)")
FORBIDDEN_CSS_TOKENS = ("@import", "url(", "http://", "https://", "expression(")


@dataclass
class ValidationReport:
    """Structured result returned by repository foundation checks."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    asset_pending: bool = False

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _load_json(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    if not path.is_file():
        report.errors.append(f"Missing required config file: {path.name}")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.errors.append(f"Invalid JSON in {path.name}: {exc}")
        return None
    if not isinstance(data, dict):
        report.errors.append(f"Root value in {path.name} must be a JSON object.")
        return None
    return data


def _check_forbidden_terms(value: Any, source: str, report: ValidationReport) -> None:
    text = json.dumps(value, ensure_ascii=False).lower()
    for term in FORBIDDEN_TERMS:
        if term in text:
            report.errors.append(f"Forbidden term '{term}' found in {source}.")


def _is_valid_https_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def validate_profile(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None

    _check_forbidden_terms(data, path.name, report)

    owner = data.get("owner")
    if not isinstance(owner, dict):
        report.errors.append("config/profile.json: 'owner' must be an object.")
        return data

    for key, expected in EXPECTED_IDENTITY.items():
        actual = owner.get(key)
        if actual != expected:
            report.errors.append(
                f"config/profile.json: owner.{key} must be {expected!r}, got {actual!r}."
            )

    focus = owner.get("focus")
    if not isinstance(focus, str) or not focus.strip():
        report.errors.append("config/profile.json: owner.focus must be a non-empty string.")

    portfolio_url = data.get("portfolio_url")
    if not isinstance(portfolio_url, str) or not _is_valid_https_url(portfolio_url):
        report.errors.append("config/profile.json: portfolio_url must be a valid https URL.")

    links = data.get("links", [])
    if not isinstance(links, list):
        report.errors.append("config/profile.json: 'links' must be a list.")
    else:
        for idx, link in enumerate(links):
            if not isinstance(link, dict):
                report.errors.append(f"config/profile.json: links[{idx}] must be an object.")
                continue
            label = link.get("label")
            url = link.get("url")
            if not isinstance(label, str) or not label.strip():
                report.errors.append(
                    f"config/profile.json: links[{idx}].label must be a non-empty string."
                )
            if url is not None and (not isinstance(url, str) or not _is_valid_https_url(url)):
                report.errors.append(
                    f"config/profile.json: links[{idx}].url must be null or a valid https URL."
                )

    report.info.append("config/profile.json: OK")
    return data


def validate_theme(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None

    portrait = data.get("portrait")
    if not isinstance(portrait, dict):
        report.errors.append("config/theme.json: 'portrait' must be an object.")
        return data

    palette = portrait.get("palette")
    expected_palette = {
        "base": "#181818",
        "shadows": "#505050",
        "midtones": "#A0A0A0",
        "highlights": "#E8E8E8",
    }
    if not isinstance(palette, dict):
        report.errors.append("config/theme.json: portrait.palette must be an object.")
    else:
        for tone, expected_hex in expected_palette.items():
            actual = palette.get(tone)
            if not isinstance(actual, str) or actual.upper() != expected_hex:
                report.errors.append(
                    f"config/theme.json: portrait.palette.{tone} must be {expected_hex}, got {actual!r}."
                )

    if portrait.get("draw_order") != EXPECTED_PORTRAIT["draw_order"]:
        report.errors.append(
            "config/theme.json: portrait.draw_order must match "
            f"{EXPECTED_PORTRAIT['draw_order']}."
        )

    display = portrait.get("display", {})
    for dim in ("desktop_width_px", "desktop_height_px"):
        val = display.get(dim)
        if not isinstance(val, int) or val <= 0:
            report.errors.append(f"config/theme.json: portrait.display.{dim} must be a positive int.")

    themes = data.get("themes")
    if not isinstance(themes, dict):
        report.errors.append("config/theme.json: 'themes' must be an object.")
    else:
        for theme_name in ("dark", "light"):
            theme = themes.get(theme_name)
            if not isinstance(theme, dict):
                report.errors.append(f"config/theme.json: themes.{theme_name} must be an object.")
                continue
            for key, value in theme.items():
                if key == "intensity":
                    if not isinstance(value, list) or not value:
                        report.errors.append(
                            f"config/theme.json: themes.{theme_name}.intensity must be a non-empty list."
                        )
                        continue
                    for color in value:
                        if not isinstance(color, str) or not HEX_COLOR_RE.match(color):
                            report.errors.append(
                                f"config/theme.json: invalid hex color {color!r} in themes.{theme_name}.intensity."
                            )
                elif not isinstance(value, str) or not HEX_COLOR_RE.match(value):
                    report.errors.append(
                        f"config/theme.json: themes.{theme_name}.{key} must be a 6-digit hex color, got {value!r}."
                    )

    report.info.append("config/theme.json: OK")
    return data


def validate_projects(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None

    _check_forbidden_terms(data, path.name, report)

    projects = data.get("projects")
    if not isinstance(projects, list) or not projects:
        report.errors.append("config/projects.json: 'projects' must be a non-empty list.")
        return data

    seen_ids: set[str] = set()
    for idx, proj in enumerate(projects):
        if not isinstance(proj, dict):
            report.errors.append(f"config/projects.json: projects[{idx}] must be an object.")
            continue
        pid = proj.get("id")
        if not isinstance(pid, str) or not pid.strip():
            report.errors.append(f"config/projects.json: projects[{idx}].id must be a non-empty string.")
        elif pid in seen_ids:
            report.errors.append(f"config/projects.json: duplicate project id {pid!r}.")
        else:
            seen_ids.add(pid)
        for field_name in ("name", "summary"):
            val = proj.get(field_name)
            if not isinstance(val, str) or not val.strip():
                report.errors.append(
                    f"config/projects.json: projects[{idx}].{field_name} must be a non-empty string."
                )
        url = proj.get("url")
        if url is not None and (not isinstance(url, str) or not _is_valid_https_url(url)):
            report.errors.append(
                f"config/projects.json: projects[{idx}].url must be null or a valid https URL."
            )
        stack = proj.get("stack")
        if not isinstance(stack, list) or not all(isinstance(s, str) and s.strip() for s in stack):
            report.errors.append(
                f"config/projects.json: projects[{idx}].stack must be a list of strings."
            )

    report.info.append(f"config/projects.json: OK ({len(projects)} draft entries)")
    return data


def validate_skills(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None

    _check_forbidden_terms(data, path.name, report)

    categories = data.get("categories")
    if not isinstance(categories, list) or not categories:
        report.errors.append("config/skills.json: 'categories' must be a non-empty list.")
        return data

    for idx, cat in enumerate(categories):
        if not isinstance(cat, dict):
            report.errors.append(f"config/skills.json: categories[{idx}] must be an object.")
            continue
        for key in ("id", "label"):
            val = cat.get(key)
            if not isinstance(val, str) or not val.strip():
                report.errors.append(
                    f"config/skills.json: categories[{idx}].{key} must be a non-empty string."
                )
        if "score" in cat or "level" in cat or "proficiency" in cat:
            report.errors.append(
                f"config/skills.json: categories[{idx}] must not contain numerical proficiency scores."
            )
        items = cat.get("items")
        if not isinstance(items, list) or not all(isinstance(i, str) and i.strip() for i in items):
            report.errors.append(
                f"config/skills.json: categories[{idx}].items must be a list of strings."
            )

    report.info.append(f"config/skills.json: OK ({len(categories)} draft categories)")
    return data


def validate_portrait(
    path: Path, report: ValidationReport, *, strict_assets: bool = False
) -> dict[str, Any] | None:
    if not path.is_file():
        message = f"Portrait source asset missing: {path.as_posix()}"
        if strict_assets:
            report.errors.append(f"{message} (strict asset check failed).")
        else:
            report.asset_pending = True
            report.warnings.append(f"{message} (ASSET PENDING — required before Phase 02).")
        return None

    raw = path.read_bytes()
    size = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    if size != EXPECTED_PORTRAIT["bytes"]:
        report.errors.append(
            f"Portrait byte size mismatch: expected {EXPECTED_PORTRAIT['bytes']}, got {size}."
        )

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        report.errors.append(f"Portrait SVG is invalid XML: {exc}")
        return None

    if _local_name(root.tag) != "svg":
        report.errors.append(f"Portrait root element must be <svg>, got {root.tag!r}.")
        return None

    for attr in ("width", "height", "viewBox"):
        expected = EXPECTED_PORTRAIT[attr]
        actual = root.attrib.get(attr)
        if actual != expected:
            report.errors.append(
                f"Portrait root {attr!r} must be {expected!r}, got {actual!r}."
            )

    for elem in root.iter():
        lname = _local_name(elem.tag)
        if lname in FORBIDDEN_SVG_TAGS:
            report.errors.append(f"Portrait contains forbidden element <{lname}>.")
        for attr_name, attr_val in elem.attrib.items():
            attr_local = _local_name(attr_name).lower()
            if attr_local.startswith("on"):
                report.errors.append(f"Portrait contains forbidden event attribute {attr_name!r}.")
            if attr_local in FORBIDDEN_SVG_ATTR_TOKENS:
                report.errors.append(f"Portrait contains forbidden reference attribute {attr_name!r}.")
            val_lower = attr_val.lower()
            if "http://" in val_lower or "https://" in val_lower or "data:image/" in val_lower:
                if attr_name not in ("xmlns",):
                    report.errors.append(
                        f"Portrait contains forbidden external or raster reference in {attr_name!r}."
                    )

    children = list(root)
    if len(children) != 4:
        report.errors.append(f"Portrait must have exactly 4 direct child paths, got {len(children)}.")
    else:
        fills: list[str] = []
        for idx, child in enumerate(children):
            if _local_name(child.tag) != "path":
                report.errors.append(
                    f"Portrait child[{idx}] must be <path>, got {child.tag!r}."
                )
                continue
            fill = child.attrib.get("fill", "").upper()
            fills.append(fill)
            if idx >= 1 and child.attrib.get("fill-rule") != "evenodd":
                report.errors.append(
                    f"Portrait tone layer path[{idx}] ({fill}) must have fill-rule='evenodd'."
                )
            if not child.attrib.get("d", "").strip():
                report.errors.append(f"Portrait path[{idx}] has empty geometry attribute 'd'.")
        if fills != EXPECTED_PORTRAIT["draw_order"]:
            report.errors.append(
                f"Portrait path fill order must be {EXPECTED_PORTRAIT['draw_order']}, got {fills}."
            )

    summary = {
        "bytes": size,
        "sha256": sha256,
        "width": root.attrib.get("width"),
        "height": root.attrib.get("height"),
        "viewBox": root.attrib.get("viewBox"),
        "paths": len(children),
    }
    report.info.append(
        f"assets/source/portrait.svg: {size} bytes, sha256={sha256}, "
        f"{summary['width']}x{summary['height']}, {summary['paths']} paths"
    )
    return summary


def validate_animated_portrait(
    path: Path,
    source_path: Path,
    report: ValidationReport,
    *,
    strict_assets: bool = False,
) -> dict[str, Any] | None:
    """Validate derived SMIL-animated portrait SVG against strict Phase 02 rules."""
    if not path.is_file():
        message = f"Animated portrait asset missing: {path.as_posix()}"
        if strict_assets:
            report.errors.append(f"{message} (strict asset check failed).")
        else:
            report.asset_pending = True
            report.warnings.append(f"{message} (ASSET PENDING).")
        return None

    if not source_path.is_file():
        report.errors.append(
            f"Cannot verify animated portrait geometry without source: {source_path.as_posix()}."
        )
        return None

    raw = path.read_bytes()
    size = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    try:
        anim_root = ET.fromstring(raw)
    except ET.ParseError as exc:
        report.errors.append(f"Animated portrait SVG is invalid XML: {exc}")
        return None

    try:
        src_root = ET.fromstring(source_path.read_bytes())
    except ET.ParseError as exc:
        report.errors.append(f"Source portrait SVG is invalid XML: {exc}")
        return None

    if _local_name(anim_root.tag) != "svg":
        report.errors.append(f"Animated portrait root must be <svg>, got {anim_root.tag!r}.")
        return None

    for attr in ("width", "height", "viewBox"):
        expected = EXPECTED_PORTRAIT[attr]
        actual = anim_root.attrib.get(attr)
        if actual != expected:
            report.errors.append(
                f"Animated portrait root {attr!r} must be {expected!r}, got {actual!r}."
            )

    seen_ids: set[str] = set()
    local_refs: list[str] = []
    style_blocks: list[str] = []
    animate_elements: list[ET.Element] = []

    for elem in anim_root.iter():
        lname = _local_name(elem.tag)
        if lname not in ALLOWED_ANIMATED_SVG_TAGS:
            report.errors.append(f"Animated portrait contains disallowed element <{lname}>.")

        elem_id = elem.attrib.get("id")
        if elem_id is not None:
            if elem_id in seen_ids:
                report.errors.append(f"Animated portrait has duplicate id {elem_id!r}.")
            else:
                seen_ids.add(elem_id)

        if lname == "style":
            style_text = elem.text or ""
            style_blocks.append(style_text)
            lower_style = style_text.lower()
            for token in FORBIDDEN_CSS_TOKENS:
                if token in lower_style:
                    report.errors.append(
                        f"Animated portrait <style> contains forbidden token {token!r}."
                    )

        if lname == "animate":
            animate_elements.append(elem)

        for attr_name, attr_val in elem.attrib.items():
            attr_local = _local_name(attr_name).lower()
            if attr_local.startswith("on"):
                report.errors.append(
                    f"Animated portrait contains forbidden event attribute {attr_name!r}."
                )
            if attr_local == "src":
                report.errors.append(
                    f"Animated portrait contains forbidden attribute {attr_name!r}."
                )
            if attr_local == "href":
                if not attr_val.startswith("#") or len(attr_val) < 2:
                    report.errors.append(
                        f"Animated portrait <{lname}> has non-local or empty href {attr_val!r}."
                    )
                else:
                    local_refs.append(attr_val[1:])
            if attr_local in ("mask", "fill") and "url(" in attr_val.lower():
                match = LOCAL_URL_REF_RE.match(attr_val.strip())
                if not match:
                    report.errors.append(
                        f"Animated portrait <{lname}> has non-local url() reference in {attr_name!r}: {attr_val!r}."
                    )
                else:
                    local_refs.append(match.group(1))
            val_lower = attr_val.lower()
            if ("http://" in val_lower or "https://" in val_lower or "data:" in val_lower) and attr_name != "xmlns":
                report.errors.append(
                    f"Animated portrait contains forbidden external/data reference in {attr_name!r}."
                )

    for target_id in local_refs:
        if target_id not in seen_ids:
            report.errors.append(
                f"Animated portrait contains unresolved local reference '#{target_id}'."
            )

    # Verify exact single canonical geometry definition per tone matching source.
    src_children = list(src_root)
    if len(src_children) == 4:
        expected_base = src_children[0]
        base_paths = [
            child for child in list(anim_root) if _local_name(child.tag) == "path"
        ]
        if len(base_paths) != 1:
            report.errors.append(
                f"Animated portrait must have exactly 1 direct base <path>, got {len(base_paths)}."
            )
        else:
            b = base_paths[0]
            if b.attrib.get("fill", "").upper() != expected_base.attrib.get("fill", "").upper():
                report.errors.append("Animated portrait base fill does not match source.")
            if b.attrib.get("d") != expected_base.attrib.get("d"):
                report.errors.append("Animated portrait base path geometry 'd' does not match source.")
            if list(b):
                report.errors.append("Animated portrait base path must not be animated.")

        defs_els = [c for c in list(anim_root) if _local_name(c.tag) == "defs"]
        if len(defs_els) != 1:
            report.errors.append(
                f"Animated portrait must contain exactly 1 <defs> element, got {len(defs_els)}."
            )
        else:
            def_paths = [c for c in list(defs_els[0]) if _local_name(c.tag) == "path"]
            if len(def_paths) != 3:
                report.errors.append(
                    f"Animated portrait <defs> must define exactly 3 tonal paths, got {len(def_paths)}."
                )
            else:
                for idx, (layer_id, dpath, spath) in enumerate(
                    zip(EXPECTED_ANIMATED_LAYER_IDS, def_paths, src_children[1:]),
                    start=1,
                ):
                    if dpath.attrib.get("id") != layer_id:
                        report.errors.append(
                            f"Animated portrait tone path {idx} id must be {layer_id!r}, "
                            f"got {dpath.attrib.get('id')!r}."
                        )
                    if dpath.attrib.get("fill", "").upper() != spath.attrib.get("fill", "").upper():
                        report.errors.append(
                            f"Animated portrait tone path {idx} fill does not match source."
                        )
                    if dpath.attrib.get("fill-rule") != spath.attrib.get("fill-rule"):
                        report.errors.append(
                            f"Animated portrait tone path {idx} fill-rule does not match source."
                        )
                    if dpath.attrib.get("d") != spath.attrib.get("d"):
                        report.errors.append(
                            f"Animated portrait tone path {idx} geometry 'd' does not match source."
                        )

            # Verify two-rectangle terminal mask with static default-open fallback.
            masks = [c for c in list(defs_els[0]) if _local_name(c.tag) == "mask"]
            if len(masks) != 1:
                report.errors.append(f"Animated portrait <defs> must contain 1 <mask>, got {len(masks)}.")
            else:
                mask_el = masks[0]
                if mask_el.attrib.get("id") != "reveal-mask":
                    report.errors.append("Mask id must be 'reveal-mask'.")
                if mask_el.attrib.get("maskUnits") != "userSpaceOnUse":
                    report.errors.append("Mask maskUnits must be 'userSpaceOnUse'.")
                rects = [c for c in list(mask_el) if _local_name(c.tag) == "rect"]
                if len(rects) != 2:
                    report.errors.append(
                        f"Terminal mask must contain exactly 2 <rect> elements, got {len(rects)}."
                    )
                else:
                    done_rect, active_rect = rects
                    if done_rect.attrib.get("height") != EXPECTED_PORTRAIT["height"]:
                        report.errors.append(
                            "Completed-rows mask rect must default to full height for static fallback."
                        )
                    if active_rect.attrib.get("y") != EXPECTED_PORTRAIT["height"]:
                        report.errors.append(
                            "Active-row mask rect must default to y=H (outside canvas) for static fallback."
                        )
                    if active_rect.attrib.get("x") != "0":
                        report.errors.append(
                            "Active-row mask rect must default to x='0'."
                        )

                    done_anims = [a for a in list(done_rect) if _local_name(a.tag) == "animate"]
                    if len(done_anims) != 1:
                        report.errors.append("Completed-rows mask rect must have 1 <animate>.")
                    else:
                        da = done_anims[0]
                        if (
                            da.attrib.get("attributeName") != "height"
                            or da.attrib.get("begin") != "0s"
                            or da.attrib.get("dur") != EXPECTED_TOTAL_DURATION
                            or da.attrib.get("calcMode") != "discrete"
                            or da.attrib.get("repeatCount") != "1"
                            or da.attrib.get("fill") != "freeze"
                        ):
                            report.errors.append("Completed-rows height animation attributes invalid.")
                        vals = da.attrib.get("values", "").split(";")
                        kts = da.attrib.get("keyTimes", "").split(";")
                        if len(vals) != EXPECTED_ROW_COUNT + 1 or len(kts) != EXPECTED_ROW_COUNT + 1:
                            report.errors.append(
                                f"Completed-rows animation must have {EXPECTED_ROW_COUNT + 1} boundaries."
                            )
                        elif vals[0] != "0" or vals[-1] != EXPECTED_PORTRAIT["height"]:
                            report.errors.append("Completed-rows animation must span 0 to full height.")

                    active_anims = {
                        a.attrib.get("attributeName"): a
                        for a in list(active_rect)
                        if _local_name(a.tag) == "animate"
                    }
                    if set(active_anims.keys()) != {"y", "x"}:
                        report.errors.append(
                            "Active-row mask rect must animate exactly 'y' and 'x'."
                        )
                    else:
                        ya = active_anims["y"]
                        if (
                            ya.attrib.get("begin") != "0s"
                            or ya.attrib.get("dur") != EXPECTED_TOTAL_DURATION
                            or ya.attrib.get("calcMode") != "discrete"
                            or ya.attrib.get("repeatCount") != "1"
                            or ya.attrib.get("fill") != "freeze"
                        ):
                            report.errors.append("Active-row y animation attributes invalid.")
                        xa = active_anims["x"]
                        if (
                            xa.attrib.get("begin") != "0s"
                            or xa.attrib.get("dur") != EXPECTED_ROW_DURATION
                            or xa.attrib.get("from") != EXPECTED_PORTRAIT["width"]
                            or xa.attrib.get("to") != "0"
                            or xa.attrib.get("repeatCount") != str(EXPECTED_ROW_COUNT)
                            or xa.attrib.get("fill") != "freeze"
                        ):
                            report.errors.append(
                                "Active-row x animation must sweep right-to-left (W->0) with finite 64 repeats."
                            )

    # Verify accessible title & desc.
    titles = [e for e in anim_root.iter() if _local_name(e.tag) == "title" and (e.text or "").strip()]
    descs = [e for e in anim_root.iter() if _local_name(e.tag) == "desc" and (e.text or "").strip()]
    if not titles:
        report.errors.append("Animated portrait must include a non-empty <title>.")
    if not descs:
        report.errors.append("Animated portrait must include a non-empty <desc>.")

    # Verify reduced-motion CSS presence.
    if not any("prefers-reduced-motion" in block for block in style_blocks):
        report.errors.append("Animated portrait must include prefers-reduced-motion CSS rule.")

    # Verify exactly 3 synchronized SMIL animate elements (height, y, x).
    if len(animate_elements) != 3:
        report.errors.append(
            f"Animated portrait must contain exactly 3 <animate> elements, got {len(animate_elements)}."
        )

    # Verify animated group (masked) and static fallback group (unmasked, unanimated).
    for group in [c for c in list(anim_root) if _local_name(c.tag) == "g"]:
        cls = group.attrib.get("class", "")
        if cls == "portrait-animated":
            if group.attrib.get("mask") != "url(#reveal-mask)":
                report.errors.append("Animated group must reference mask='url(#reveal-mask)'.")
            uses = [u for u in list(group) if _local_name(u.tag) == "use"]
            if [u.attrib.get("href") for u in uses] != [f"#{i}" for i in EXPECTED_ANIMATED_LAYER_IDS]:
                report.errors.append("Animated group <use> hrefs must match tonal layer order.")
        elif cls == "portrait-static":
            if "mask" in group.attrib:
                report.errors.append("Static fallback group must not be masked.")
            uses = [u for u in list(group) if _local_name(u.tag) == "use"]
            if [u.attrib.get("href") for u in uses] != [f"#{i}" for i in EXPECTED_ANIMATED_LAYER_IDS]:
                report.errors.append("Static fallback group <use> hrefs must match tonal layer order.")
            for use_el in uses:
                if list(use_el):
                    report.errors.append("Static fallback <use> must not contain animation.")

    summary = {
        "bytes": size,
        "sha256": sha256,
        "width": anim_root.attrib.get("width"),
        "height": anim_root.attrib.get("height"),
        "viewBox": anim_root.attrib.get("viewBox"),
        "animate_count": len(animate_elements),
    }
    report.info.append(
        f"{path.name}: {size} bytes, sha256={sha256}, "
        f"{summary['width']}x{summary['height']}, {summary['animate_count']} animate node(s)"
    )
    return summary


def validate_identity(
    path: Path,
    profile: dict[str, Any] | None,
    report: ValidationReport,
    *,
    strict_assets: bool = False,
) -> dict[str, Any] | None:
    """Validate derived animated identity panel SVG against strict Phase 03 rules."""
    if not path.is_file():
        message = f"Identity panel asset missing: {path.as_posix()}"
        if strict_assets:
            report.errors.append(f"{message} (strict asset check failed).")
        else:
            report.asset_pending = True
            report.warnings.append(f"{message} (ASSET PENDING).")
        return None

    raw = path.read_bytes()
    size = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        report.errors.append(f"Identity SVG is invalid XML: {exc}")
        return None

    if _local_name(root.tag) != "svg":
        report.errors.append(f"Identity SVG root must be <svg>, got {root.tag!r}.")
        return None

    if root.attrib.get("viewBox") != EXPECTED_IDENTITY_VIEWBOX:
        report.errors.append(
            f"Identity SVG viewBox must be {EXPECTED_IDENTITY_VIEWBOX!r}, got {root.attrib.get('viewBox')!r}."
        )

    seen_ids: set[str] = set()
    local_refs: list[str] = []
    style_blocks: list[str] = []
    animate_elements: list[ET.Element] = []
    text_contents: list[str] = []

    for elem in root.iter():
        lname = _local_name(elem.tag)
        if lname not in ALLOWED_IDENTITY_SVG_TAGS:
            report.errors.append(f"Identity SVG contains disallowed element <{lname}>.")

        elem_id = elem.attrib.get("id")
        if elem_id is not None:
            if elem_id in seen_ids:
                report.errors.append(f"Identity SVG has duplicate id {elem_id!r}.")
            else:
                seen_ids.add(elem_id)

        if lname == "style":
            style_text = elem.text or ""
            style_blocks.append(style_text)
            sanitized_style = SAFE_FONT_DATA_URL_RE.sub("", style_text)
            lower_style = sanitized_style.lower()
            for token in FORBIDDEN_CSS_TOKENS:
                if token in lower_style:
                    report.errors.append(
                        f"Identity SVG <style> contains forbidden token {token!r}."
                    )

        if lname == "animate":
            animate_elements.append(elem)

        if lname == "text" and elem.text:
            text_contents.append(elem.text)

        for attr_name, attr_val in elem.attrib.items():
            attr_local = _local_name(attr_name).lower()
            if attr_local.startswith("on"):
                report.errors.append(
                    f"Identity SVG contains forbidden event attribute {attr_name!r}."
                )
            if attr_local == "src":
                report.errors.append(
                    f"Identity SVG contains forbidden attribute {attr_name!r}."
                )
            if attr_local == "href":
                if not attr_val.startswith("#") or len(attr_val) < 2:
                    report.errors.append(
                        f"Identity SVG <{lname}> has non-local or empty href {attr_val!r}."
                    )
                else:
                    local_refs.append(attr_val[1:])
            if attr_local == "clip-path" and "url(" in attr_val.lower():
                match = LOCAL_URL_REF_RE.match(attr_val.strip())
                if not match:
                    report.errors.append(
                        f"Identity SVG <{lname}> has non-local clip-path ref {attr_val!r}."
                    )
                else:
                    local_refs.append(match.group(1))
            val_lower = attr_val.lower()
            if ("http://" in val_lower or "https://" in val_lower) and attr_name != "xmlns":
                report.errors.append(
                    f"Identity SVG contains forbidden external URL in {attr_name!r}."
                )
            if "data:" in val_lower and not val_lower.startswith("data:font/woff2;base64,"):
                report.errors.append(
                    f"Identity SVG contains forbidden data URI in {attr_name!r}."
                )

    for target_id in local_refs:
        if target_id not in seen_ids:
            report.errors.append(
                f"Identity SVG contains unresolved local reference '#{target_id}'."
            )

    joined_text = " ".join(text_contents)
    for term in FORBIDDEN_TERMS:
        if term in joined_text.lower():
            report.errors.append(f"Identity SVG text contains forbidden term {term!r}.")

    if profile is not None:
        owner = profile.get("owner", {})
        for key in ("primary_name", "secondary_name", "tagline"):
            expected_val = owner.get(key)
            if expected_val and expected_val not in text_contents:
                report.errors.append(
                    f"Identity SVG missing exact configured owner.{key} ({expected_val!r})."
                )

    if not any("prefers-reduced-motion" in block for block in style_blocks):
        report.errors.append("Identity SVG must include prefers-reduced-motion CSS rule.")

    titles = [e for e in root.iter() if _local_name(e.tag) == "title" and (e.text or "").strip()]
    descs = [e for e in root.iter() if _local_name(e.tag) == "desc" and (e.text or "").strip()]
    if not titles:
        report.errors.append("Identity SVG must include a non-empty <title>.")
    if not descs:
        report.errors.append("Identity SVG must include a non-empty <desc>.")

    if not animate_elements:
        report.errors.append("Identity SVG must include SMIL <animate> elements.")
    else:
        for anim in animate_elements:
            if (
                anim.attrib.get("attributeName") != "width"
                or anim.attrib.get("begin") != "0s"
                or anim.attrib.get("dur") != "5s"
                or anim.attrib.get("repeatCount") != "1"
                or anim.attrib.get("fill") != "freeze"
            ):
                report.errors.append("Identity SVG <animate> attributes must be 5s one-shot freeze width reveal.")

    groups = {c.attrib.get("class"): c for c in list(root) if _local_name(c.tag) == "g"}
    if "identity-animated" not in groups or "identity-static" not in groups:
        report.errors.append("Identity SVG must contain both identity-animated and identity-static groups.")
    else:
        for use_el in list(groups["identity-static"]):
            if "clip-path" in use_el.attrib:
                report.errors.append("Static fallback identity <use> must not be clipped.")

    summary = {
        "bytes": size,
        "sha256": sha256,
        "viewBox": root.attrib.get("viewBox"),
        "lines": len(text_contents),
        "animate_count": len(animate_elements),
    }
    report.info.append(
        f"{path.name}: {size} bytes, sha256={sha256}, "
        f"{summary['lines']} text line(s), {summary['animate_count']} animate node(s)"
    )
    return summary


def validate_dynamic_svg(
    path: Path,
    report: ValidationReport,
    *,
    strict_assets: bool = False,
) -> dict[str, Any] | None:
    """Validate a generated dynamic visualization SVG against strict Phase 05 rules."""
    if not path.is_file():
        message = f"Dynamic SVG asset missing: {path.as_posix()}"
        if strict_assets:
            report.errors.append(f"{message} (strict asset check failed).")
        else:
            report.asset_pending = True
            report.warnings.append(f"{message} (ASSET PENDING).")
        return None

    raw = path.read_bytes()
    size = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        report.errors.append(f"{path.name}: invalid XML: {exc}")
        return None

    if _local_name(root.tag) != "svg":
        report.errors.append(f"{path.name}: root element must be <svg>.")
        return None
    if not root.attrib.get("viewBox"):
        report.errors.append(f"{path.name}: missing viewBox attribute.")

    titles = [e for e in root.iter() if _local_name(e.tag) == "title" and (e.text or "").strip()]
    descs = [e for e in root.iter() if _local_name(e.tag) == "desc" and (e.text or "").strip()]
    if not titles:
        report.errors.append(f"{path.name}: missing non-empty <title>.")
    if not descs:
        report.errors.append(f"{path.name}: missing non-empty <desc>.")

    for elem in root.iter():
        lname = _local_name(elem.tag)
        if lname not in ALLOWED_DYNAMIC_SVG_TAGS:
            report.errors.append(f"{path.name}: disallowed element <{lname}>.")
        if lname == "style":
            sanitized = SAFE_FONT_DATA_URL_RE.sub("", elem.text or "").lower()
            for token in FORBIDDEN_CSS_TOKENS:
                if token in sanitized:
                    report.errors.append(f"{path.name}: <style> contains forbidden token {token!r}.")
        for attr_name, attr_val in elem.attrib.items():
            attr_local = _local_name(attr_name).lower()
            if attr_local.startswith("on") or attr_local in ("href", "src"):
                report.errors.append(f"{path.name}: forbidden attribute {attr_name!r}.")
            val_lower = attr_val.lower()
            if ("http://" in val_lower or "https://" in val_lower) and attr_name != "xmlns":
                report.errors.append(f"{path.name}: forbidden external URL in {attr_name!r}.")

    summary = {"bytes": size, "sha256": sha256, "viewBox": root.attrib.get("viewBox")}
    report.info.append(f"{path.name}: {size} bytes, sha256={sha256}, viewBox={summary['viewBox']}")
    return summary


def validate_focus(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None
    _check_forbidden_terms(data, path.name, report)
    items = data.get("items")
    if not isinstance(items, list) or len(items) != 4:
        report.errors.append("config/focus.json: 'items' must contain exactly 4 entries.")
        return data
    seen: set[str] = set()
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            report.errors.append(f"config/focus.json: items[{idx}] must be an object.")
            continue
        for key in ("id", "title", "description"):
            val = item.get(key)
            if not isinstance(val, str) or not val.strip():
                report.errors.append(f"config/focus.json: items[{idx}].{key} must be non-empty.")
        if item.get("id") in seen:
            report.errors.append(f"config/focus.json: duplicate id {item.get('id')!r}.")
        seen.add(str(item.get("id", "")))
    report.info.append(f"config/focus.json: OK ({len(items)} items)")
    return data


def validate_stack(path: Path, report: ValidationReport) -> dict[str, Any] | None:
    data = _load_json(path, report)
    if data is None:
        return None
    _check_forbidden_terms(data, path.name, report)
    groups = data.get("groups")
    if not isinstance(groups, list) or not groups:
        report.errors.append("config/stack.json: 'groups' must be a non-empty list.")
        return data
    seen_slugs: set[str] = set()
    total = 0
    for g_idx, group in enumerate(groups):
        if not isinstance(group, dict):
            report.errors.append(f"config/stack.json: groups[{g_idx}] must be an object.")
            continue
        techs = group.get("technologies")
        if not isinstance(techs, list) or not techs:
            report.errors.append(f"config/stack.json: groups[{g_idx}].technologies must be non-empty.")
            continue
        for tech in techs:
            slug = tech.get("slug") if isinstance(tech, dict) else None
            name = tech.get("name") if isinstance(tech, dict) else None
            if not isinstance(slug, str) or not slug.strip() or not isinstance(name, str) or not name.strip():
                report.errors.append(f"config/stack.json: invalid tech entry in groups[{g_idx}].")
                continue
            if slug in seen_slugs:
                report.errors.append(f"config/stack.json: duplicate slug {slug!r}.")
            seen_slugs.add(slug)
            total += 1
    if total != 15:
        report.errors.append(f"config/stack.json: expected exactly 15 technologies, got {total}.")
    report.info.append(f"config/stack.json: OK ({total} technologies in {len(groups)} groups)")
    return data


def validate_h1_svg(path: Path, report: ValidationReport, *, strict_assets: bool = False) -> dict[str, Any] | None:
    if not path.is_file():
        if strict_assets:
            report.errors.append(f"H1 SVG missing: {path.as_posix()} (strict asset check failed).")
        return None
    raw = path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        report.errors.append(f"{path.name}: invalid XML: {exc}")
        return None
    if _local_name(root.tag) != "svg" or not root.attrib.get("viewBox"):
        report.errors.append(f"{path.name}: must be <svg> with viewBox.")
        return None
    seen_ids: set[str] = set()
    hrefs: list[str] = []
    for elem in root.iter():
        lname = _local_name(elem.tag)
        if lname not in ALLOWED_H1_SVG_TAGS:
            report.errors.append(f"{path.name}: disallowed element <{lname}>.")
        eid = elem.attrib.get("id")
        if eid is not None:
            if eid in seen_ids:
                report.errors.append(f"{path.name}: duplicate id {eid!r}.")
            seen_ids.add(eid)
        if lname == "style":
            sanitized = SAFE_FONT_DATA_URL_RE.sub("", elem.text or "").lower()
            for token in FORBIDDEN_CSS_TOKENS:
                if token in sanitized:
                    report.errors.append(f"{path.name}: <style> contains forbidden token {token!r}.")
        for attr_name, attr_val in elem.attrib.items():
            al = _local_name(attr_name).lower()
            if al.startswith("on") or al == "src":
                report.errors.append(f"{path.name}: forbidden attribute {attr_name!r}.")
            if al == "href":
                if not attr_val.startswith("#"):
                    report.errors.append(f"{path.name}: non-local href {attr_val!r}.")
                else:
                    hrefs.append(attr_val[1:])
            vl = attr_val.lower()
            if ("http://" in vl or "https://" in vl) and attr_name != "xmlns":
                report.errors.append(f"{path.name}: forbidden external URL in {attr_name!r}.")
    for ref in hrefs:
        if ref not in seen_ids:
            report.errors.append(f"{path.name}: unresolved local reference '#{ref}'.")
    summary = {"bytes": len(raw), "sha256": sha256, "viewBox": root.attrib.get("viewBox")}
    report.info.append(f"{path.name}: {len(raw)} bytes, sha256={sha256}, viewBox={summary['viewBox']}")
    return summary


def validate_repository(root: Path, *, strict_assets: bool = False) -> ValidationReport:
    report = ValidationReport()
    config_dir = root / "config"
    source_portrait = root / "assets" / "source" / "portrait.svg"
    animated_portrait = root / "assets" / "generated" / "static" / "portrait-animated.svg"
    identity_panel = root / "assets" / "generated" / "static" / "identity.svg"
    dynamic_dir = root / "assets" / "generated" / "dynamic"
    profile = validate_profile(config_dir / "profile.json", report)
    validate_theme(config_dir / "theme.json", report)
    validate_projects(config_dir / "projects.json", report)
    validate_skills(config_dir / "skills.json", report)
    if (config_dir / "focus.json").is_file():
        validate_focus(config_dir / "focus.json", report)
    stack = validate_stack(config_dir / "stack.json", report) if (config_dir / "stack.json").is_file() else None
    validate_portrait(source_portrait, report, strict_assets=strict_assets)
    if animated_portrait.is_file():
        validate_animated_portrait(
            animated_portrait, source_portrait, report, strict_assets=strict_assets
        )
    elif strict_assets:
        report.info.append(
            "assets/generated/static/portrait-animated.svg: not generated yet (skipped)."
        )
    if identity_panel.is_file():
        validate_identity(identity_panel, profile, report, strict_assets=strict_assets)
    elif strict_assets:
        report.info.append(
            "assets/generated/static/identity.svg: not generated yet (skipped)."
        )
    for h1_name in ("engineering-philosophy.svg", "profile-architecture.svg"):
        h1_path = root / "assets" / "generated" / "static" / h1_name
        if h1_path.is_file():
            validate_h1_svg(h1_path, report, strict_assets=strict_assets)
    badges_dir = root / "assets" / "generated" / "static" / "badges"
    if stack is not None and badges_dir.is_dir():
        expected_slugs = [
            f"{t['slug']}.svg" for g in stack.get("groups", []) for t in g.get("technologies", [])
        ]
        actual_files = sorted(p.name for p in badges_dir.glob("*.svg"))
        if sorted(expected_slugs) != actual_files:
            report.errors.append(
                f"Badge file mismatch: expected {len(expected_slugs)}, got {len(actual_files)}."
            )
        else:
            badge_bytes = sum((badges_dir / fn).stat().st_size for fn in actual_files)
            for fn in actual_files:
                r = ValidationReport()
                validate_h1_svg(badges_dir / fn, r, strict_assets=strict_assets)
                report.errors.extend(r.errors)
            report.info.append(f"badges/: OK ({len(actual_files)} badges, {badge_bytes} bytes total)")
    for dyn_name in DYNAMIC_SVG_FILES:
        dyn_path = dynamic_dir / dyn_name
        if dyn_path.is_file():
            validate_dynamic_svg(dyn_path, report, strict_assets=strict_assets)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Phase 01 configuration files and approved source portrait."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--strict-assets",
        action="store_true",
        help="Fail if assets/source/portrait.svg is missing instead of flagging ASSET PENDING.",
    )
    args = parser.parse_args(argv)

    report = validate_repository(args.root, strict_assets=args.strict_assets)
    for line in report.info:
        print(f"[INFO] {line}")
    for line in report.warnings:
        print(f"[WARN] {line}")
    for line in report.errors:
        print(f"[ERROR] {line}")

    if report.errors:
        print(f"Validation FAILED ({len(report.errors)} error(s)).")
        return 1
    if report.asset_pending:
        print("Validation PASSED with warnings (asset pending).")
        return 0
    print("Validation PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
