"""Validate converted Quarto QMD sources and rendered HTML documentation."""

from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
QGIS_SRC = REPO_ROOT / "docs" / "qgis"
SITE_ROOT = REPO_ROOT / "docs" / "_site"
QGIS_OUT = SITE_ROOT / "qgis"

RST_PATTERNS = [
    ("rst-role", re.compile(r":(?:ref|doc|download|material-outlined):`")),
    (
        "rst-directive",
        re.compile(
            r"^\s*\.\.\s+(?:image|subfigure|note|tip|warning|important|admonition|"
            r"code-block|code|list-table|table|toctree|grid|grid-item-card)::",
            re.M,
        ),
    ),
    ("rst-label", re.compile(r"^\s*\.\.\s+_[a-zA-Z0-9_-]+:\s*$", re.M)),
    ("rst-orphan", re.compile(r"^\s*:orphan:\s*$", re.M)),
]

HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


class PageParser(HTMLParser):
    """Collect element IDs, image sources, and anchor hrefs from an HTML file."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.images: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if element_id := attr_map.get("id"):
            self.ids.add(element_id)
        if tag == "img" and (src := attr_map.get("src")):
            self.images.append(src)
        elif tag == "a" and (href := attr_map.get("href")):
            self.links.append(href)


def strip_comments(text: str) -> str:
    return HTML_COMMENT_RE.sub("", text)


def check_qmd_sources(errors: list[str]) -> list[Path]:
    qmd_files = sorted(QGIS_SRC.rglob("*.qmd"))
    if not qmd_files:
        errors.append(f"No .qmd files found under {QGIS_SRC}")
        return []

    for qmd in qmd_files:
        rel = qmd.relative_to(QGIS_SRC)
        html = QGIS_OUT / rel.with_suffix(".html")
        if not html.is_file():
            errors.append(f"Missing rendered HTML for {rel.as_posix()}: expected {html}")

        cleaned = strip_comments(qmd.read_text(encoding="utf-8"))
        for name, pattern in RST_PATTERNS:
            for match in pattern.finditer(cleaned):
                line = cleaned[: match.start()].count("\n") + 1
                errors.append(f"Leftover {name} in docs/qgis/{rel.as_posix()}:{line}: {match.group(0).strip()!r}")

    return qmd_files


def check_rendered_html(errors: list[str]) -> tuple[int, int, int]:
    html_files = sorted(QGIS_OUT.rglob("*.html"))
    parsed: dict[Path, PageParser] = {}

    for html in html_files:
        raw = html.read_text(encoding="utf-8")
        cleaned = strip_comments(raw)
        rel = html.relative_to(QGIS_OUT).as_posix()
        for name, pattern in RST_PATTERNS:
            if name in ("rst-role", "rst-orphan"):
                for match in pattern.finditer(cleaned):
                    errors.append(f"Leftover {name} in rendered docs/_site/qgis/{rel}: {match.group(0).strip()!r}")

        parser = PageParser()
        parser.feed(raw)
        parsed[html.resolve()] = parser

    image_count = 0
    link_count = 0

    for html_path, parser in parsed.items():
        rel_html = html_path.relative_to(QGIS_OUT).as_posix()

        for src in parser.images:
            parts = urlsplit(src)
            if parts.scheme or parts.netloc or src.startswith("data:"):
                continue
            target = (html_path.parent / unquote(parts.path)).resolve()
            image_count += 1
            if not target.is_file() or not target.is_relative_to(SITE_ROOT.resolve()):
                errors.append(f"Broken image in {rel_html}: {src!r}")

        for href in parser.links:
            parts = urlsplit(href)
            if parts.scheme or parts.netloc or href.startswith("mailto:"):
                continue

            fragment = unquote(parts.fragment)
            path_part = unquote(parts.path)

            if not path_part:
                if fragment:
                    link_count += 1
                    if fragment not in parser.ids:
                        errors.append(f"Missing same-page anchor #{fragment} in {rel_html}")
                continue

            if not path_part.endswith(".html"):
                continue

            target = (html_path.parent / path_part).resolve()
            link_count += 1
            if not target.is_file() or not target.is_relative_to(SITE_ROOT.resolve()):
                errors.append(f"Broken internal link in {rel_html}: {href!r}")
                continue

            if fragment:
                target_parser = parsed.get(target)
                if target_parser is None:
                    target_parser = PageParser()
                    target_parser.feed(target.read_text(encoding="utf-8"))
                    parsed[target] = target_parser
                if fragment not in target_parser.ids:
                    errors.append(f"Missing target anchor #{fragment} for link {href!r} in {rel_html}")

    return len(html_files), image_count, link_count


def main() -> int:
    errors: list[str] = []
    qmd_files = check_qmd_sources(errors)
    page_count, image_count, link_count = check_rendered_html(errors)

    if errors:
        print(f"Documentation check failed with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"Documentation check passed: {len(qmd_files)} QMD files, {page_count} rendered HTML pages, "
        f"{image_count} image references, {link_count} internal links verified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
