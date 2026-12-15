"""Check the repository's inline Markdown links without a renderer or network access."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _prose(page):
    lines = []
    fence = ""
    for line in page.read_text(encoding="utf-8").splitlines():
        if fence:
            closing = line.strip()
            if closing.startswith(fence) and not closing.strip(fence[0]):
                fence = ""
        elif match := re.match(r"^\s*(`{3,}|~{3,})", line):
            fence = match[1]
        else:
            lines.append(line)
    return re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.DOTALL)


def _anchors(page):
    prose = _prose(page)
    anchors = set(re.findall(r"""<a\s+[^>]*?\b(?:id|name)=["']([^"']+)["']""", prose))
    for title in re.findall(r"^#{1,6}[ \t]+(.+)", prose, re.MULTILINE):
        slug = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        anchor = slug
        suffix = 0
        while anchor in anchors:
            suffix += 1
            anchor = f"{slug}-{suffix}"
        anchors.add(anchor)
    return anchors


def _links(page):
    # Labels can wrap across lines or include code parameters such as `[[126,30,10]]`.
    prose = re.sub(r"`[^`]*`", "", _prose(page))
    for image, href in re.findall(r"(!?)\[[^\]]*\]\((\S+?)\)", prose):
        url = urlsplit(href)
        if url.scheme or url.netloc:
            continue
        target = (page.parent / unquote(url.path)).resolve() if url.path else page
        if target.is_dir() and (target / "README.md").is_file():
            target /= "README.md"
        yield image, href, target, unquote(url.fragment)


def test_documentation_links():
    pages = set(DOCS.rglob("*.md")) | {
        ROOT / name for name in ("README.md", "formal/README.md", "report/README.md")
    }
    broken = []
    for page in sorted(pages):
        for _, href, target, fragment in _links(page):
            if not target.is_relative_to(ROOT) or not target.exists():
                broken.append(f"{page.relative_to(ROOT)} -> {href}")
            elif fragment and target.suffix == ".md" and fragment not in _anchors(target):
                broken.append(f"{page.relative_to(ROOT)} -> {href} (missing anchor)")
    assert not broken, "\n".join(broken)


def test_documentation_navigation():
    def check_missing(missing, reason):
        paths = [str(page.relative_to(ROOT)) for page in sorted(missing)]
        assert not paths, f"{reason}: {', '.join(paths)}"

    pages = set(DOCS.rglob("*.md"))
    start = DOCS / "README.md"
    indexes = {start} | {
        folder / "README.md"
        for page in pages
        for folder in page.parents
        if folder.is_relative_to(DOCS)
    }
    check_missing(indexes - pages, "Missing section indexes")

    # Direct links in both directions make the whole tree navigable from its root.
    links = {
        page: {target for image, _, target, _ in _links(page) if not image}
        for page in pages | {ROOT / "README.md"}
    }
    parents = {
        page: (page.parent.parent if page in indexes else page.parent) / "README.md"
        for page in pages
    }
    unlisted = {page for page, parent in parents.items() if page not in links[parent]}
    check_missing(unlisted, "Missing from parent README.md")
    stranded = {page for page, parent in parents.items() if parent not in links[page]}
    check_missing(stranded, "Missing link back to parent README.md")
