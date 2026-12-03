"""The site built as plain files for GitHub Pages (scripts/build_site.py)."""

from __future__ import annotations

import html
import re

import pytest

from kanjian import i18n
from scripts.build_site import MARKER, address, build, site_root
from tests.conftest import DATA

WORK_IDS = sorted(p.stem for p in DATA.glob("*.json"))
LINK = re.compile(r'(?:href|src)="([^"]*)"|http-equiv="refresh" content="0; url=([^"]*)"')
SCRIPT = re.compile(r"<script\b([^>]*)>")


@pytest.fixture(scope="module", params=["/creativityInnovation/", "/"], ids=["github-pages", "own-domain"])
def site(request, tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    build(out, request.param)
    return out, site_root(request.param)


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_every_page_is_built_in_each_language(site):
    out, _ = site
    paths = ["", "gallery/", "gallery/painting/", "gallery/calligraphy/", "about/", *(f"w/{w}/" for w in WORK_IDS)]
    for lang, html_lang in (("zh", "zh-CN"), ("en", "en")):
        for path in paths:
            assert f'<html lang="{html_lang}"' in read(out / lang / path / "index.html"), lang + "/" + path
    assert (out / "static" / "img" / "works" / "npm-1195.jpg").is_file()


def test_every_link_leads_to_a_page_or_file_that_was_built(site):
    out, root = site
    for page in out.rglob("*.html"):
        text = read(page)
        for url in (html.unescape(a or b) for a, b in LINK.findall(text)):
            if url.startswith(("https://", "http://")):
                continue
            path, _, fragment = url.partition("#")
            target = page
            if path:
                assert path.startswith(root) and "?" not in path, f"{page}: {url}"
                target = out / path[len(root) :] / ("index.html" if path.endswith("/") else "")
                assert target.is_file(), f"{page}: {url}"
            if fragment:
                assert f'id="{fragment}"' in read(target), f"{page}: {url}"


def test_the_language_switch_leads_to_the_same_page_in_the_other_language(site):
    out, root = site
    page = read(out / "en" / "w" / "npm-1195" / "index.html")
    assert f'<a href="{root}zh/w/npm-1195/" lang="zh" hreflang="zh">中文</a>' in page
    page = read(out / "zh" / "gallery" / "calligraphy" / "index.html")
    assert f'<a href="{root}en/gallery/calligraphy/" lang="en" hreflang="en">English</a>' in page


def test_the_gallery_filters_are_pages_of_their_own(site):
    out, root = site
    page = read(out / "en" / "gallery" / "calligraphy" / "index.html")
    assert f'href="{root}en/w/npm-14901/"' in page  # Huaisu
    assert f'href="{root}en/w/npm-1195/"' not in page  # Fan Kuan, a painting
    assert f'<a href="{root}en/gallery/calligraphy/" aria-current="true">Calligraphy</a>' in page


def test_every_page_carries_the_apps_security_policy(site, client):
    out, _ = site
    rules = client.get("/").headers["Content-Security-Policy"].split("; ")
    policy = "; ".join(rule for rule in rules if not rule.startswith("frame-ancestors"))
    for page in out.rglob("*.html"):
        text = read(page)
        assert f'<meta charset="utf-8">\n  <meta http-equiv="Content-Security-Policy" content="{policy}">' in text, page
        referrer = "no-referrer" if page == out / "index.html" else "same-origin"
        assert f'<meta name="referrer" content="{referrer}">' in text, page
        # every script is a file, so the policy can forbid scripts written into the page
        assert all("src=" in tag or 'type="application/json"' in tag for tag in SCRIPT.findall(text)), page


def test_the_front_door_sends_visitors_on_in_their_language(site):
    out, root = site
    page = read(out / "index.html")
    assert f'<link rel="alternate" hreflang="zh" href="{root}zh/">' in page
    assert f'<link rel="alternate" hreflang="en" href="{root}en/">' in page
    # for browsers that ask for neither, and without scripts: the app's own default
    assert f'<link rel="alternate" hreflang="x-default" href="{root}zh/">' in page
    assert f'<noscript><meta http-equiv="refresh" content="0; url={root}zh/"></noscript>' in page
    assert page.index('hreflang="x-default"') < page.index(f'<script src="{root}static/js/choose-language.js">')


def test_the_not_found_page_works_from_any_address(site):
    out, root = site
    page = read(out / "404.html")
    assert i18n.t("not_found_title", "zh") in page  # the app's default language
    assert f'href="{root}static/css/kanjian.css"' in page and f'href="{root}zh/gallery/"' in page


def test_a_link_to_a_page_the_site_does_not_build_is_an_error():
    assert address("work", {"work_id": "npm-1195"}, "en") == "en/w/npm-1195/"
    with pytest.raises(ValueError):
        address("api_works", {}, "en")
    with pytest.raises(ValueError):
        address("gallery", {"page": 2}, "en")


def test_building_again_replaces_the_last_build(tmp_path):
    data, static, out = tmp_path / "works", tmp_path / "static", tmp_path / "site"
    data.mkdir()
    static.mkdir()
    build(out, "/", data_dir=data, static_dir=static)
    left_over = out / "en" / "w" / "gone" / "index.html"
    left_over.parent.mkdir(parents=True)
    left_over.write_text("from an older build")
    build(out, "/", data_dir=data, static_dir=static)
    assert (out / MARKER).is_file() and (out / "en" / "index.html").is_file()
    assert not left_over.exists()


def test_building_into_a_folder_of_other_files_is_refused(tmp_path):
    (tmp_path / "notes.txt").write_text("mine")
    with pytest.raises(ValueError):
        build(tmp_path, "/")
    assert [p.name for p in tmp_path.iterdir()] == ["notes.txt"]
