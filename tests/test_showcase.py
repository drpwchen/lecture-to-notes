"""The committed example pages (showcase/site/) match the settings they are built from.

Standard library only: a page that was not rebuilt after a change fails here, before it is
published. tools/build_showcase.py makes the pages.
"""
import html
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOW = os.path.join(ROOT, "showcase")


def _read(*parts):
    with open(os.path.join(SHOW, *parts), encoding="utf-8") as fh:
        return fh.read()


CONF = json.loads(_read("showcase.json"))
TALKS = [t["dir"] for t in CONF["talks"]]


def _attr(page, pattern):
    return re.findall(pattern, page)


@pytest.mark.parametrize("folder", ["", *TALKS])
def test_full_addresses_use_the_configured_site(folder):
    page = _read("site", folder, "index.html")
    base = CONF["site_url"] + (folder + "/" if folder else "")
    assert _attr(page, r'<meta property="og:url" content="([^"]+)"') == [base]
    assert _attr(page, r'<link rel="canonical" href="([^"]+)"') == [base]
    (picture,) = _attr(page, r'<meta property="og:image" content="([^"]+)"')
    assert picture.startswith(base)
    assert os.path.isfile(os.path.join(SHOW, "site", *picture[len(CONF["site_url"]):].split("/")))


def test_no_page_names_the_old_address():
    old = "drpwchen.github.io/lecture-to-notes"
    for folder, _, names in os.walk(os.path.join(SHOW, "site")):
        for n in names:
            if n.endswith((".html", ".js", ".css", ".svg")):
                with open(os.path.join(folder, n), encoding="utf-8") as fh:
                    assert old not in fh.read(), n


def test_front_page_links_to_the_course():
    url = CONF["course"]["url"]
    assert url.startswith("https://")
    assert f'<a class="btn" href="{html.escape(url)}">課程與報名</a>' in _read("site", "index.html")


def test_front_page_shows_the_course_as_configured():
    page = _read("site", "index.html")
    for key in ("title", "when", "where"):
        assert html.escape(CONF["course"][key]) in page, key


def test_every_page_says_a_first_version_needs_reading():
    assert '<p class="note notice">' in _read("site", "index.html")
    for d in TALKS:
        notice = json.loads(_read("src", d, "source.json"))["notice"]
        assert f'<p class="home-notice">{html.escape(notice)}</p>' in _read("site", d, "index.html")


def test_pages_carry_the_current_viewer_styles():
    """The viewer changed and the example pages were not made again: rebuild them."""
    with open(os.path.join(ROOT, "scripts", "layout2", "viewer.css"), encoding="utf-8") as fh:
        rules = [x.strip() for x in fh if re.match(r"\s*[.#][\w-].*\{.*\}\s*$", x)]
    assert len(rules) > 100
    for d in TALKS:
        page = _read("site", d, "index.html")
        assert [r for r in rules if r not in page] == [], d
