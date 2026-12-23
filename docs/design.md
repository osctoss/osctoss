# Design Direction

This document captures the single recommended visual direction and draft layout for the `osctoss/osctoss` GitHub profile. It is a **Phase 01 design specification only**; the live `README.md` has not been modified.

## Visual Principles

- **Monochromatic and restrained:** Strict grayscale palette derived from the approved charcoal portrait. No colorful tech-badge dashboards, decorative emojis, or gradients.
- **Identity hierarchy:** **Manish Patel** is primary and visibly dominant; **Osctoss** sits directly beneath as secondary branding.
- **Tagline (exact wording):** `Rather None Than One`.
- **Engineering-only focus:** Computer Science, AI and Software Engineering. No filmmaking content, links, or creative section.
- **Locked portrait background:** The `#181818` charcoal base is preserved in both GitHub dark and light themes.

## Recommended Layout Wireframe

Desktop target (subject to real GitHub renderer verification in Phase 06):

```text
+-------------------------------------------------------------------------+
|  +----------------------+   MANISH PATEL                                |
|  |                      |   Osctoss                                     |
|  |   [Animated Vector   |   -----------------------------------------   |
|  |    Portrait SVG]     |   Computer Science, AI & Software Engineering |
|  |                      |                                               |
|  |   #181818 base       |   "Rather None Than One"                      |
|  |   ~320 x 400 px      |                                               |
|  +----------------------+   [Portfolio] (real Markdown link below)      |
+-------------------------------------------------------------------------+

## About
Short, owner-approved engineering introduction (2–3 sentences).

## Activity
[Dynamic stats SVG]            [Dynamic languages SVG]
[Dynamic 365-day ASCII-inspired contribution calendar SVG]
Data scope note: rolling 365 completed UTC days, public-safe API metrics.

## Selected Projects
Curated list (real Markdown text and verified links only; no star-sorting).
1. Portfolio AI Assistant
2. Raja Mega Mart
3. SmartAir (simulation)
4. Lumora
5. Smart Mess App

## Technical Capabilities
Category-based lists only (no numerical proficiency scores).

## Links
Engineering portfolio and any additional owner-verified links.
```

Narrow / mobile flow: GitHub does not support arbitrary responsive CSS inside README Markdown. If a two-column HTML layout proves brittle or causes tiny text on narrow viewports, the fallback is a clean stacked vertical flow: portrait centered/top (`~280–320 px`), identity directly underneath, followed by native Markdown sections.

## Theme Handling (Dark & Light)

- **Portrait:** Fixed charcoal palette (`#181818` base, `#505050` shadows, `#A0A0A0` midtones, `#E8E8E8` highlights) in both themes.
- **Non-portrait SVGs (proposed tokens in `config/theme.json`):**
  - **Dark theme:** `#0D1117` canvas, `#161B22` surface, `#30363D` border, `#E8E8E8` / `#A0A0A0` / `#737373` text; 5-step grayscale intensity scale (`#21262D` → `#E8E8E8`).
  - **Light theme:** `#FFFFFF` canvas, `#F6F8FA` surface, `#D0D7DE` border, `#181818` / `#505050` / `#6E7781` text; 5-step grayscale intensity scale (`#EBEDF0` → `#181818`).
  - GitHub `<picture>` with `prefers-color-scheme` can serve matching light/dark dynamic SVGs in Phase 05/06 (to be verified on GitHub).

## Content Ownership Split

- **Human-editable Markdown (`README.md`):** Section headings, About copy, real clickable links, Selected Projects, Technical Capabilities, data scope notes, credits link. Ensures screen-reader semantics and full functionality even without SVG animation.
- **SVG assets:** Animated vector portrait, optional hero identity lockup, and dynamic data visualizations (stats, languages, contribution calendar).
- **Configuration (`config/*.json`):** Structured source of truth for identity, locked design tokens, and curated drafts.

## Implemented Portrait Animation (Phase 02 Final — Terminal-Style Row Write)

- **Asset path:** `assets/generated/static/portrait-animated.svg` (canonical geometry defined once inside `<defs>` and reused via local fragment `<use href="#...">`).
- **Generator:** `python -m scripts.generate_portrait` (deterministic, stdlib only).
- **Technique:** Two-rectangle user-space SVG `<mask id="reveal-mask">` (`1122 × 1402`) applied simultaneously to all three tonal `<use>` references; the `#181818` charcoal base remains outside the mask and permanently visible. No JS, external resources, fonts, cursor graphics, or geometry changes.
- **Grid & timing (exact terminating decimals):**
  - `N = 64` horizontal rows, each `h = 1402 / 64 = 21.90625` user units tall (~6.25 px at 320 px display width).
  - Row duration: `5 / 64 = 0.078125 s` (78.125 ms; 12.8 rows/s). Total duration: `5.000 s`, played once (`fill="freeze"`).
  - **Completed-rows rect (`#reveal-done`):** `x=0, y=0, width=1122`; `height` steps discretely `0 → 21.90625 → … → 1402` over `5s` (`repeatCount="1"`, `fill="freeze"`). Defaults to `height="1402"` for SMIL-unaware fallback.
  - **Active-row rect (`#reveal-active`):** `width=1122, height=21.90625`; `y` steps discretely `0 → … → 1402` over `5s` (`repeatCount="1"`, `fill="freeze"`), while `x` sweeps linearly **right-to-left** from `1122` to `0` (`dur="0.078125s"`, `repeatCount="64"`, `fill="freeze"`). Defaults to `x="0", y="1402"` (outside canvas) for static fallback.
  - Milestones: `t=1.25 s` (16 rows / y=350.5), `t=2.50 s` (32 rows / y=701), `t=3.75 s` (48 rows / y=1051.5), `t=5.00 s+` (64 rows / complete, frozen indefinitely).
- **Fallback & reduced motion:**
  - SMIL-unaware renderers show the full portrait immediately via default mask geometry (`height="1402"`, active rect at `y="1402"`).
  - Companion unmasked, unanimated `.portrait-static` group swaps in under `@media (prefers-reduced-motion: reduce)`.
  - `assets/source/portrait.svg` remains available as a strictly static fallback.

## Implemented Identity Panel (Phase 03)

- **Asset path:** `assets/generated/static/identity.svg` (`viewBox="0 0 440 400"`, matching portrait height `400 px`).
- **Generator:** `python -m scripts.generate_identity` (deterministic, stdlib only; reads `config/profile.json` and `config/theme.json`).
- **Exact copy & visual hierarchy (left-aligned, `x=28`, `#181818` background):**
  1. `Manish Patel` — `#E8E8E8`, `40px` bold (`y=122`)
  2. `Osctoss` — `#A0A0A0`, `22px` regular (`y=158`)
  3. `Computer Science` — `#A0A0A0`, `18px` regular (`y=212`)
  4. `AI · Software Engineering` — `#A0A0A0`, `18px` regular (`y=240`)
  - Restrained `#505050` 1px divider hairline (`y=274`, `x=28..412`)
  5. `Rather None Than One` — `#E8E8E8`, `18px` regular (`y=310`)
- **Animation (5.000 s one-shot left-to-right stepped character reveal via per-line `<clipPath>`):**
  - `Manish Patel`: `0.15–1.15 s`
  - `Osctoss`: `1.20–1.80 s`
  - `Computer Science`: `1.85–2.80 s`
  - `AI · Software Engineering`: `2.85–3.85 s`
  - `Rather None Than One`: `3.90–4.85 s`
  - `4.85–5.00 s+`: complete and frozen (`fill="freeze"`, `repeatCount="1"`).
- **Fallback & reduced motion:**
  - Clip rectangles default to full open width (`408 px`) so SMIL-unaware renderers show every line completely.
  - Companion unclipped `.identity-static` group activates under `@media (prefers-reduced-motion: reduce)`.
- **Typography (embedded JetBrains Mono 2.304):** Minimal offline WOFF subsets generated with `fontTools.subset` (`assets/fonts/JetBrainsMono-Bold-identity.woff` 1,748 bytes, `assets/fonts/JetBrainsMono-Regular-identity.woff` 2,676 bytes; SIL OFL 1.1 license at `assets/fonts/OFL.txt`) are embedded directly as base64 data URIs inside `identity.svg`. Zero external font requests. Fallback stack: `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`.

## Implemented Dynamic Visualizations (Phase 05)

All three graphics are static, standalone, valid SVGs rendered from validated Phase 04 normalized JSON using fixed `#181818` charcoal surfaces, `#30363D` hairlines, monochrome grayscale hierarchy, and embedded offline `JetBrains Mono 2.304` Basic Latin WOFF subsets (`assets/fonts/JetBrainsMono-Regular-dynamic.woff` 6,260 bytes, `JetBrainsMono-Bold-dynamic.woff` 6,312 bytes):

- **`assets/generated/dynamic/stats.svg` (`760 × 128`):** Compact 3-column summary strip (`Contributions` / last 365 completed UTC days, `Public repos` / owned non-fork profile excluded, `Stars received` / across cohort repositories).
- **`assets/generated/dynamic/contributions.svg` (`760 × 408`):** Two-band (27 + 26 weeks) Sunday→Saturday ASCII calendar covering all 365 completed UTC days with fixed intensity bins (`0 = ·` `#707070`, `1–2 = :` `#8C8C8C`, `3–5 = +` `#A8A8A8`, `6–9 = *` `#C8C8C8`, `10+ = #` `#E8E8E8`), full-month prioritized labels (e.g. `Jan` prioritized over a partial starting `Dec` week), blank outside-window padding, and explicit legend.
- **`assets/generated/dynamic/languages.svg` (`760 × 398`):** **LANGUAGES ACROSS PROJECTS** — ranked horizontal repository-presence bars (top 8 from `languages.by_repository`, denominator = eligible public non-fork repo count, `count / total`), concise remaining count (`N more languages detected`), no `Other` summed bar, and no byte-share column. Counts overlap across repos.

## Implemented Static Enhancements (Phase H1 — Not Yet Wired Into README)

- **`assets/generated/static/engineering-philosophy.svg` (`760 × 380`):** 5-step vertical systems diagram (`Problem → System → Architecture → Implementation → Evaluation`) with dashed `continuous evaluation` feedback arrow returning to `Problem` (no redundant internal heading; improved `#C4C4C4` secondary text contrast). Subtle `1.8 s` single-play SMIL opacity reveal (`fill="freeze"`, default `opacity="1"`, `prefers-reduced-motion` static fallback).
- **`assets/generated/static/profile-architecture.svg` (`760 × 176`):** Static 5-stage horizontal pipeline (`GitHub Actions → GitHub GraphQL API → Python Processing → Custom SVG Generator → GitHub README`; no redundant internal heading, bumped `12px`/`10px` typography for narrow viewports).
- **`assets/generated/static/badges/*.svg` (15 monochrome icon-and-label badges):** `height="34"`, `18×18` monochrome logos vendored from **Simple Icons v16.41.0 (`CC0-1.0`)** in `config/badge_icons.json`, `#181818` surface, `#30363D` 1px border, `#E8E8E8` JetBrains Mono label, automatic text-only fallback if an icon is absent.
- **Configs:** `config/focus.json` (4 ordered active-exploration areas), `config/stack.json` (4 ordered groups, 15 unique technologies), and `config/badge_icons.json` (15 vendored 24×24 SVG paths).

## Typography Plan

- Candidate font for SVG graphics: **JetBrains Mono** (SIL OFL 1.1).
- Not bundled or installed in Phase 01. If adopted later, use an offline subsetted WOFF2 embedded directly in the SVG with its license included in the repository—never a CDN request.
- Fallback monospace stack: `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`.

## GitHub Renderer Constraints

- No arbitrary CSS, JavaScript, or interactive widgets in README Markdown.
- SVGs embedded via `<img>` / `<picture>` cannot execute scripts or load external resources.
- Layout, theme switching, animation playback, and alt text must be tested live on GitHub before final release.

## Pending Owner Decisions

1. Final **About** copy (2–3 concise engineering sentences).
2. Confirm whether to display education line (`B.Tech Computer Science and Engineering, Rajasthan Technical University, expected May 2027`).
3. Confirm final engineering portfolio URL/route (`https://osctoss.vercel.app/`) and any additional verified public links (e.g., LinkedIn).
4. Confirm exact public names, descriptions, stacks, and URLs for the 5 curated project candidates (`config/projects.json`).
5. Confirm exact technologies to list under the 6 skill categories (`config/skills.json`).
6. Approve or refine the non-portrait light/dark grayscale tokens and whether to include optional streak or weekly sparkline visualizations.
