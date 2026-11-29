#!/usr/bin/env python3
"""Build a GitHub Pages site from the research/ folder."""

from __future__ import annotations

import html
import os
import re
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import quote

import markdown

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "research"
OUT = ROOT / "site"
STYLE_SRC = Path(__file__).resolve().parent / "style.css"
FAVICON_SRC = Path(__file__).resolve().parent / "favicon.svg"
FAVICON = Path("favicon.svg")

EXTENSIONS = ["extra", "sane_lists", "smarty", "toc"]
EXTENSION_CONFIGS = {"toc": {"permalink": False}}
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
TICKER_RE = re.compile(r"^([A-Za-z0-9.]+)-report$", re.IGNORECASE)
MD_LINK_RE = re.compile(r'href="([^"]+?)\.md(#[^"]*)?"')
MARKDOWN_SUFFIXES = {".md", ".markdown"}
PROJECTS = (
    ("EMCLOUD", "https://github.com/Pubmarks/emcloud", "https://pubmarks.github.io/emcloud/"),
    ("Datasets", "https://github.com/Pubmarks/datasets", "https://pubmarks.github.io/datasets/"),
)
MENU_SCRIPT = """<script>
(function () {
  var root = document.body;
  var button = document.querySelector(".menu-toggle");
  var sidebar = document.getElementById("sidebar");
  if (!button || !sidebar) return;

  var desktop = window.matchMedia("(min-width: 960px)");

  function syncHeaderHeight() {
    var header = document.querySelector(".top");
    if (header) {
      document.documentElement.style.setProperty(
        "--header-h",
        header.getBoundingClientRect().height + "px"
      );
    }
  }

  function isOpen() {
    return root.classList.contains("menu-open");
  }

  function setOpen(next) {
    root.classList.toggle("menu-open", next);
    button.setAttribute("aria-expanded", next ? "true" : "false");
    button.setAttribute("aria-label", next ? "Close menu" : "Open menu");
  }

  button.addEventListener("click", function () {
    setOpen(!isOpen());
  });

  document.querySelectorAll("[data-menu-dismiss]").forEach(function (el) {
    el.addEventListener("click", function () {
      setOpen(false);
      button.focus();
    });
  });

  sidebar.addEventListener("click", function (event) {
    if (event.target.closest("a")) setOpen(false);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && isOpen()) {
      setOpen(false);
      button.focus();
    }
  });

  desktop.addEventListener("change", function (event) {
    if (event.matches) setOpen(false);
  });

  syncHeaderHeight();
  window.addEventListener("resize", syncHeaderHeight);
})();
</script>"""


@dataclass(frozen=True)
class Page:
    source: Path
    output: Path
    title: str
    when: date | None
    ticker: str | None
    text: str | None


def main() -> None:
    pages = collect_pages()
    write_site(pages)
    print(f"{len(pages)} file{'s' if len(pages) != 1 else ''}")
    for page in pages:
        print(f"- {page.source.as_posix()} -> {page.output.as_posix()}")


def collect_pages() -> list[Page]:
    if not RESEARCH.is_dir():
        return []

    pages: list[Page] = []
    files = sorted(path for path in RESEARCH.rglob("*") if path.is_file())
    for path in files:
        relative = path.relative_to(RESEARCH)
        if any(part.startswith(".") for part in relative.parts):
            continue

        source = Path("research") / relative
        when = folder_date(relative)
        if path.suffix.lower() in MARKDOWN_SUFFIXES:
            text = read_utf8(path)
            ticker_match = TICKER_RE.fullmatch(path.stem)
            pages.append(
                Page(
                    source=source,
                    output=source.with_suffix(".html"),
                    title=title_from(text, path.stem),
                    when=when,
                    ticker=ticker_match.group(1).upper() if ticker_match else None,
                    text=text,
                )
            )
        else:
            pages.append(
                Page(
                    source=source,
                    output=source,
                    title=path.name,
                    when=when,
                    ticker=None,
                    text=None,
                )
            )
    return pages


def folder_date(relative: Path) -> date | None:
    parts = relative.parts
    if len(parts) < 4:
        return None
    year, month, day = parts[0], parts[1], parts[2]
    if not (year.isdigit() and month.isdigit() and day.isdigit()):
        return None
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SystemExit(f"{path}: not valid UTF-8 ({exc})") from exc


def title_from(text: str, fallback: str) -> str:
    match = H1_RE.search(text)
    if not match:
        return fallback
    title = re.sub(r"[`*_]", "", match.group(1)).strip()
    return title or fallback


def write_site(pages: list[Page]) -> None:
    if not STYLE_SRC.is_file():
        raise SystemExit(f"missing stylesheet: {STYLE_SRC}")
    if not FAVICON_SRC.is_file():
        raise SystemExit(f"missing favicon: {FAVICON_SRC}")
    if OUT.resolve() == ROOT.resolve():
        raise SystemExit("refusing to write the site over the repository root")
    if OUT.exists():
        shutil.rmtree(OUT)

    stylesheet = Path("assets/style.css")
    (OUT / stylesheet).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(STYLE_SRC, OUT / stylesheet)
    shutil.copyfile(FAVICON_SRC, OUT / FAVICON)

    for page in pages:
        destination = OUT / page.output
        destination.parent.mkdir(parents=True, exist_ok=True)
        if page.text is None:
            shutil.copy2(ROOT / page.source, destination)
        else:
            destination.write_text(render_article(page, stylesheet), encoding="utf-8")

    (OUT / "index.html").write_text(render_index(pages, stylesheet), encoding="utf-8")
    (OUT / "404.html").write_text(render_not_found(stylesheet), encoding="utf-8")


def render_article(page: Page, stylesheet: Path) -> str:
    fragment = markdown.markdown(
        page.text or "",
        extensions=EXTENSIONS,
        extension_configs=EXTENSION_CONFIGS,
        output_format="html",
    )
    fragment = rewrite_md_links(fragment)
    fragment = fragment.replace("<table>", '<div class="table-wrap"><table>').replace(
        "</table>", "</table></div>"
    )

    style = rel_href(page.output, stylesheet)
    icon = rel_href(page.output, FAVICON)
    home = rel_href(page.output, Path("index.html"))
    kicker_bits = [bit for bit in (page.ticker, format_date(page.when) if page.when else None) if bit]
    kicker = " · ".join(kicker_bits) if kicker_bits else page.source.as_posix()
    body = f"""{topbar(home, include_nav=True)}
<main class="wrap">
  <p class="kicker">{html.escape(kicker)}</p>
  <article class="prose">
{fragment}
  </article>
  <p class="source">Source: {html.escape(page.source.as_posix())}</p>
</main>"""
    return shell(title=f"{page.title} · Pubmarks", stylesheet=style, icon=icon, body=body)


def render_index(pages: list[Page], stylesheet: Path) -> str:
    style = rel_href(Path("index.html"), stylesheet)
    icon = rel_href(Path("index.html"), FAVICON)
    noun = "file" if len(pages) == 1 else "files"
    sections = []
    for label, group in group_pages(pages):
        items = []
        for page in group:
            href = rel_href(Path("index.html"), page.output)
            if page.ticker:
                row = (
                    f'<a class="entry" href="{href}">'
                    f'<span class="ticker">{html.escape(page.ticker)}</span>'
                )
            else:
                row = f'<a class="entry entry-plain" href="{href}">'
            items.append(
                "<li>"
                f"{row}"
                '<span class="meta">'
                f'<span class="title">{html.escape(page.title)}</span>'
                f'<span class="path">{html.escape(page.source.as_posix())}</span>'
                "</span></a></li>"
            )
        sections.append(
            '<section class="group">'
            f"<h2>{html.escape(label)}</h2>"
            f'<ul class="entries">{"".join(items)}</ul>'
            "</section>"
        )

    listing = "".join(sections) if sections else '<p class="empty">No files in research/ yet.</p>'
    body = f"""{topbar("index.html", include_nav=False)}
<main class="wrap">
  <p class="kicker">Research</p>
  <h1 class="page-title">Pubmarks Research</h1>
  <p class="count">{len(pages)} {noun}</p>
  {listing}
</main>"""
    return shell(title="Research · Pubmarks", stylesheet=style, icon=icon, body=body)


def render_not_found(stylesheet: Path) -> str:
    style = rel_href(Path("404.html"), stylesheet)
    icon = rel_href(Path("404.html"), FAVICON)
    home = rel_href(Path("404.html"), Path("index.html"))
    body = f"""{topbar(home, include_nav=True)}
<main class="wrap">
  <h1 class="page-title">Page not found</h1>
  <p class="empty"><a href="{home}">Back to Home</a></p>
</main>"""
    return shell(title="Page not found · Pubmarks", stylesheet=style, icon=icon, body=body)


def group_pages(pages: list[Page]) -> list[tuple[str, list[Page]]]:
    def sort_key(page: Page) -> tuple:
        ordinal = -page.when.toordinal() if page.when else 0
        return (
            page.when is None,
            ordinal,
            (page.ticker or page.title).lower(),
            page.source.as_posix(),
        )

    groups: list[tuple[str, list[Page]]] = []
    for page in sorted(pages, key=sort_key):
        label = format_date(page.when) if page.when else "Undated"
        if groups and groups[-1][0] == label:
            groups[-1][1].append(page)
        else:
            groups.append((label, [page]))
    return groups


def rewrite_md_links(fragment: str) -> str:
    def replace(match: re.Match[str]) -> str:
        anchor = match.group(2) or ""
        target = quote(match.group(1), safe="/.-_~")
        return f'href="{target}.html{anchor}"'

    return MD_LINK_RE.sub(replace, fragment)


def format_date(value: date) -> str:
    return f"{value.strftime('%B')} {value.day}, {value.year}"


def rel_href(from_output: Path, to_output: Path) -> str:
    relative = Path(os.path.relpath(to_output, from_output.parent)).as_posix()
    return quote(relative, safe="/#")


HOME_ICON = (
    '<svg class="home-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
    '<path d="M4 10.8 12 4l8 6.8V20H4Z" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round"/>'
    '<path d="M10 20v-6h4v6" fill="none" stroke="currentColor" '
    'stroke-width="1.7" stroke-linejoin="round"/>'
    "</svg>"
)


def topbar(home: str, include_nav: bool) -> str:
    nav = (
        f'<a class="nav" href="{home}" aria-label="Home">{HOME_ICON}</a>'
        if include_nav
        else ""
    )
    return (
        '<header class="top">'
        f'<a class="brand" href="{home}">Pubmarks</a>'
        '<div class="top-end">'
        f"{nav}"
        '<button class="menu-toggle" type="button" aria-expanded="false" aria-controls="sidebar" aria-label="Open menu">'
        '<span class="menu-bars" aria-hidden="true"></span>'
        "</button>"
        "</div>"
        "</header>"
    )


def sidebar() -> str:
    items = []
    for name, git, web in PROJECTS:
        label = html.escape(name)
        items.append(
            '<li class="project">'
            f'<span class="project-name">{label}</span>'
            '<span class="chips">'
            f"{chip(git, 'Git', f'{name} Git repository')}"
            f"{chip(web, 'Web', f'{name} website')}"
            "</span>"
            "</li>"
        )
    return (
        '<aside id="sidebar" class="sidebar">'
        '<p class="kicker sidebar-label">Projects</p>'
        '<nav aria-label="Projects">'
        f'<ul class="projects">{"".join(items)}</ul>'
        "</nav>"
        "</aside>"
    )


def chip(href: str, label: str, accessible_name: str) -> str:
    return (
        f'<a class="chip" href="{html.escape(href, quote=True)}"'
        f' aria-label="{html.escape(accessible_name)}">{html.escape(label)}</a>'
    )


def shell(*, title: str, stylesheet: str, icon: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="icon" href="{html.escape(icon, quote=True)}" type="image/svg+xml">
<link rel="stylesheet" href="{html.escape(stylesheet, quote=True)}">
</head>
<body>
{sidebar()}
<button class="menu-backdrop" type="button" aria-label="Close menu" tabindex="-1" data-menu-dismiss></button>
<div class="frame">
{body}
</div>
{MENU_SCRIPT}
</body>
</html>
"""


if __name__ == "__main__":
    main()
