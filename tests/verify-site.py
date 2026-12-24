"""Validate v4.0.0 Preview public handbook, single-view interactive plates, redirect stubs, zero binary media, and modern web invariants."""
from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

SITE_ROOT = Path(__file__).resolve().parents[1] / "site"
REPO_ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_RE = re.compile(
    r"/home/lenovo|/home/gnc|/mnt/robot-data|(?:^|[\s`'\"(])\.local/"
    r"|docs/handoff|docs/archive|docs/superpowers|artifacts/research"
    r"|\.am-toolbar|\bam-source\b"
    r"|\b(?:sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|dckr_pat_[A-Za-z0-9_-]{20,})\b"
)

FORBIDDEN_MULTIVIEW_TOKENS = (
    "diagram-view-switch",
    "data-viz-view-mode",
    "data-svg-fallback",
    "diagram-flow-filters",
    "diagram-tabs-bar",
    "diagram-tab-btn",
)


class SiteHtmlAuditor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []
        self.ids: list[str] = []
        self.has_color_scheme_meta = False
        self.has_site_nav = False
        self.has_until_found = False
        self.static_diagram_imgs: list[str] = []
        self.viz_figures = 0
        self.noscript_depth = 0
        self.videos: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "noscript":
            self.noscript_depth += 1
        amap = dict(attrs)
        for key in ("href", "src", "poster", "data"):
            val = amap.get(key)
            if val:
                self.refs.append(val)
        if amap.get("id"):
            self.ids.append(amap["id"])
        if tag == "meta" and amap.get("name") == "color-scheme" and amap.get("content") == "light dark":
            self.has_color_scheme_meta = True
        if tag == "nav" and amap.get("aria-label") == "主导航":
            self.has_site_nav = True
        if amap.get("hidden") == "until-found":
            self.has_until_found = True
        if tag == "img" and self.noscript_depth == 0 and "assets/diagrams/" in (amap.get("src") or ""):
            self.static_diagram_imgs.append(amap.get("src") or "")
        if tag == "figure" and amap.get("data-viz-enhanced") == "true":
            self.viz_figures += 1
        if tag == "video":
            self.videos.append(amap)

    def handle_endtag(self, tag: str) -> None:
        if tag == "noscript" and self.noscript_depth > 0:
            self.noscript_depth -= 1


def main() -> None:
    assert (SITE_ROOT / ".nojekyll").is_file(), "Missing site/.nojekyll"
    release_path = SITE_ROOT / "release.json"
    manifest_path = SITE_ROOT / "media-manifest.json"
    assert release_path.is_file(), "Missing site/release.json"
    assert manifest_path.is_file(), "Missing site/media-manifest.json"
    assert (SITE_ROOT / "assets" / "facri-viz.js").is_file(), "Missing site/assets/facri-viz.js"
    assert (SITE_ROOT / "assets" / "facri-viz.css").is_file(), "Missing site/assets/facri-viz.css"

    # 1. Zero video binaries and zero dangling symlinks anywhere in the git repository / site tree
    for ext in ("*.mp4", "*.webm", "*.mov", "*.mkv"):
        binaries = list(REPO_ROOT.rglob(ext))
        assert not binaries, f"Forbidden binary video files found: {binaries[:5]}"
    for root_str, dirnames, filenames in os.walk(SITE_ROOT, followlinks=False):
        rp = Path(root_str)
        for name in [*dirnames, *filenames]:
            assert not (rp / name).is_symlink(), f"Forbidden symlink in published site: {(rp / name).relative_to(SITE_ROOT)}"

    # 2. Verify release manifest & media manifest (51 pages + 136 redirects + 17 post-2026-11-20 clips)
    release = json.loads(release_path.read_text(encoding="utf-8"))
    pages = release.get("pages", [])
    expected_pages = {row["file"] for row in pages}
    assert len(expected_pages) == 51, f"Expected 51 pages, got {len(expected_pages)}"
    assert "index.html" in expected_pages, "index.html missing from release.json"
    redirects_count = int(release.get("redirects_count", 0))
    assert redirects_count == 136, f"Expected 136 redirects, got {redirects_count}"

    media = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert media.get("release_tag") == "media-v4.0", f"Unexpected release_tag: {media.get('release_tag')}"
    clips = media.get("clips", [])
    assert len(clips) == 17, f"Expected 17 curated clips in media-manifest.json, got {len(clips)}"
    for clip in clips:
        rec_date = str(clip.get("recorded_date", ""))
        assert rec_date >= "2026-11-20", f"Pre-2026-11-20 clip forbidden: {clip.get('id')} ({rec_date})"
        url = clip.get("url", "")
        assert url.startswith("https://github.com/gao377/gao377.github.io/releases/download/media-v4.0/"), url
        poster_rel = clip.get("poster", "")
        assert poster_rel and (SITE_ROOT / "assets" / poster_rel).is_file(), f"Missing poster for {clip.get('id')}: {poster_rel}"

    svgs = list((SITE_ROOT / "assets" / "diagrams").glob("*.svg"))
    assert len(svgs) == 39, f"Expected 39 SVG diagrams, got {len(svgs)}"

    # 3. Verify all generated HTML files & internal links
    all_html = sorted(SITE_ROOT.rglob("*.html"))
    roadbook_entry = SITE_ROOT / "yunnan" / "index.html"
    assert roadbook_entry in all_html, "Missing roadbook"
    roadbook = (roadbook_entry.parent / "map.html").read_text(encoding="utf-8")
    assert "const evidence=" in roadbook and "guide.bin" not in roadbook, "Expected a directly accessible roadbook"
    screenshots = set(re.findall(r'"proof/([0-9]+\.(?:png|jpg))"', roadbook))
    assert screenshots, "Missing roadbook screenshots"
    for name in screenshots:
        assert (roadbook_entry.parent / "proof" / name).is_file(), f"Missing roadbook screenshot {name}"
    assert len(all_html) == len(expected_pages) + redirects_count + 2, (
        f"HTML count mismatch: on disk={len(all_html)}, expected={len(expected_pages)}+{redirects_count}+2 roadbook"
    )

    site_resolved = SITE_ROOT.resolve()
    total_viz_figures = 0
    for html_file in all_html:
        rel = html_file.relative_to(SITE_ROOT).as_posix()
        text = html_file.read_text(encoding="utf-8")
        assert not FORBIDDEN_RE.search(text), f"Forbidden private or slop content in {rel}"
        for tok in FORBIDDEN_MULTIVIEW_TOKENS:
            assert tok not in text, f"Forbidden multi-view diagram token {tok!r} in {rel}"

        auditor = SiteHtmlAuditor()
        auditor.feed(text)
        dups = [k for k, v in Counter(auditor.ids).items() if v > 1]
        assert not dups, f"Duplicate DOM IDs in {rel}: {dups[:5]}"
        assert not auditor.static_diagram_imgs, f"Inert <img> diagram tags remain outside <noscript> in {rel}: {auditor.static_diagram_imgs}"
        total_viz_figures += auditor.viz_figures

        for ref in auditor.refs:
            parsed = urlparse(ref)
            if parsed.scheme or not parsed.path or ref.startswith("#"):
                continue
            target = (html_file.parent / unquote(parsed.path)).resolve()
            assert target.is_relative_to(site_resolved) and target.is_file(), f"Broken link in {rel}: {ref}"

        if rel in expected_pages:
            assert auditor.has_color_scheme_meta, f"Missing <meta name='color-scheme'> in {rel}"
            assert auditor.has_site_nav, f"Missing semantic <nav aria-label='主导航'> in {rel}"
            if rel == "index.html":
                assert auditor.has_until_found, "Portal index.html must use hidden='until-found' for accessible switcher"
                assert auditor.videos, "Portal index.html missing showcase <video> elements"
                assert auditor.videos[0].get("loading") is None, "Above-the-fold portal hero video must NOT have loading='lazy'"
                assert auditor.videos[0].get("width") and auditor.videos[0].get("height"), "Hero video must specify width & height"
                for offscreen in auditor.videos[1:]:
                    assert offscreen.get("loading") == "lazy", "Secondary portal switcher video should use loading='lazy'"
            else:
                for vid in auditor.videos:
                    assert vid.get("loading") == "lazy", f"Below-fold video in {rel} should use loading='lazy'"
                    assert vid.get("width") and vid.get("height"), f"Video in {rel} must specify explicit width & height"

    assert total_viz_figures >= 80, f"Expected >= 80 interactive single-view figures across handbook pages, got {total_viz_figures}"
    print(
        f"Verified {len(expected_pages)} handbook pages, {redirects_count} redirect stubs, "
        f"{len(svgs)} SVGs ({total_viz_figures} single-view interactive plates), {len(clips)} post-2026-11-20 external media refs, and 0 repo video binaries."
    )


if __name__ == "__main__":
    main()
