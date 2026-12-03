"""The app in a real browser: page quality checks, phone layout, the loading screen,
the handscroll viewer and read-aloud.

Uses the Google Chrome installed on this computer (no extra download). If it
cannot be started, these tests are skipped rather than failed; the checks
script says so, and CI installs a browser so they always run there.
"""

from __future__ import annotations

import re
import threading

import pytest
from werkzeug.serving import make_server

from kanjian import i18n
from tests.conftest import ROOT

pytestmark = pytest.mark.browser
AXE = ROOT / "tests" / "vendor" / "axe.min.js"
PAGES = [
    "/",
    "/gallery",
    "/gallery?category=calligraphy",
    "/about",
    "/w/npm-1195",
    "/w/npm-1194",
    "/w/npm-3",
    "/w/met-39901",
    "/w/nope",
]
LOADING = "document.documentElement.classList.contains('is-loading')"

# A stand-in for the browser's voice: offers some voices, records what would be said,
# and finishes each line quickly.
FAKE_SPEECH = """
(() => {
  window.__spoken = [];
  const voices = [
    { name: 'Eddy (Chinese (China mainland))', lang: 'zh-CN', localService: true },
    { name: 'Tingting', lang: 'zh-CN', localService: true },
    { name: 'Samantha', lang: 'en-US', localService: true },
    { name: 'Ava (Premium)', lang: 'en-US', localService: true },
  ];
  class Utterance { constructor(text) { this.text = text; this.lang = ''; } }
  const synth = {
    getVoices: () => voices,
    addEventListener: () => {},
    cancel: () => {},
    speak(u) {
      window.__spoken.push({ text: u.text, lang: u.lang, voice: u.voice ? u.voice.name : null });
      setTimeout(() => { u.onstart && u.onstart(); setTimeout(() => u.onend && u.onend(), 5); }, 5);
    },
  };
  Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
  window.SpeechSynthesisUtterance = Utterance;
})();
"""

SCROLL_LEFT_OF_END = (
    "(() => { const f = document.querySelector('.viewer-frame');"
    " return f.scrollWidth - f.clientWidth - f.scrollLeft; })()"
)


@pytest.fixture(scope="module")
def base_url():
    from app import create_app

    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        launched = None
        for options in ({"channel": "chrome"}, {}):
            try:
                launched = p.chromium.launch(headless=True, **options)
                break
            except Exception:  # noqa: BLE001 - try the next way of finding a browser
                continue
        if launched is None:
            pytest.skip("no Chrome or Chromium available for browser tests")
        yield launched
        launched.close()


@pytest.fixture
def make_page(browser):
    contexts = []

    def make(lang="en", width=390, script=True, init: list[str] | None = None, still=False, csp=False):
        ctx = browser.new_context(
            viewport={"width": width, "height": 844},
            locale="en-US" if lang == "en" else "zh-CN",
            java_script_enabled=script,
            reduced_motion="reduce" if still else "no-preference",
            # Set aside only so axe can be injected; csp=True keeps it, to show nothing breaks it.
            bypass_csp=not csp,
        )
        contexts.append(ctx)
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda exc: page.errors.append(str(exc)))
        # Broken files (images, scripts, styles) count as errors; a page's own 404 status does not.
        page.on(
            "console",
            lambda msg: (
                msg.type == "error"
                and not msg.text.startswith("Failed to load resource")
                and page.errors.append(msg.text)
            ),
        )
        page.on(
            "response",
            lambda r: (
                r.status >= 400 and r.request.resource_type != "document" and page.errors.append(f"{r.status} {r.url}")
            ),
        )
        for item in init or []:
            page.add_init_script(item)
        return page

    yield make
    for ctx in contexts:
        ctx.close()


def settle(page):
    """Wait for the home screen's loading screen, if it is showing, to clear. (Waiting on a
    selector, not a script, works under the page's own Content-Security-Policy too.)"""
    page.locator("html:not(.is-loading)").wait_for(state="attached", timeout=8_000)


# --- page quality and layout ---------------------------------------------------------


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("path", PAGES)
def test_pages_pass_the_axe_checker_and_load_cleanly(make_page, base_url, path, lang):
    page = make_page(lang)
    page.goto(f"{base_url}{path}")
    settle(page)
    page.add_script_tag(path=str(AXE))
    result = page.evaluate("axe.run(document, { resultTypes: ['violations'] })")
    problems = [f"{v['id']} ({v['impact']}): {v['help']} — {len(v['nodes'])} element(s)" for v in result["violations"]]
    assert problems == [], "\n".join(problems)
    assert page.errors == []


@pytest.mark.parametrize("width", [320, 390, 1280])
@pytest.mark.parametrize("path", ["/", "/gallery", "/about", "/w/npm-1195", "/w/npm-1194", "/w/npm-909", "/w/npm-3"])
def test_no_sideways_page_scrolling(make_page, base_url, path, width):
    page = make_page("en", width=width)
    page.goto(f"{base_url}{path}")
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0, f"{path} is {overflow}px wider than a {width}px screen"


@pytest.mark.parametrize("path", ["/", "/gallery"])
def test_every_image_on_the_home_screen_and_in_the_gallery_loads(make_page, base_url, path):
    page = make_page("en", width=1280)
    page.goto(f"{base_url}{path}")
    page.evaluate("Promise.all([...document.images].map(i => { i.loading = 'eager'; return i.decode(); }))")
    broken = page.evaluate("[...document.images].filter(i => !i.naturalWidth).map(i => i.src)")
    assert broken == []
    assert page.errors == []


# --- loading screen and home screen ----------------------------------------------------


def test_arriving_shows_the_loading_screen_then_the_home_screen(make_page, base_url):
    page = make_page("en", width=1280)
    page.goto(f"{base_url}/", wait_until="domcontentloaded")
    assert page.evaluate(LOADING)
    assert page.locator(".loader").is_visible()
    settle(page)
    assert page.locator(".loader").is_hidden()
    assert page.locator(".home-title").is_visible()
    assert page.locator(".home-hero-image").is_visible()
    assert page.errors == []


def test_coming_back_to_the_home_screen_skips_the_loading_screen(make_page, base_url):
    page = make_page("en", width=1280)
    page.goto(f"{base_url}/gallery")
    page.click(".site-nav a[href='/']")
    page.wait_for_url(f"{base_url}/")
    assert not page.evaluate(LOADING)
    assert page.locator(".home-title").is_visible()


def test_a_click_skips_the_loading_screen(make_page, base_url):
    page = make_page("en", width=1280)
    page.goto(f"{base_url}/", wait_until="domcontentloaded")
    page.mouse.click(20, 20)
    page.wait_for_function(f"!{LOADING}", timeout=1_500)


def test_loading_screen_is_brief_and_still_with_reduced_motion(make_page, base_url):
    page = make_page("en", width=1280, still=True)
    page.goto(f"{base_url}/", wait_until="domcontentloaded")
    assert page.evaluate("getComputedStyle(document.querySelector('.loader-seal')).animationName") == "none"
    page.wait_for_function(f"!{LOADING}", timeout=2_500)


def test_without_javascript_there_is_no_loading_screen(make_page, base_url):
    page = make_page("en", script=False)
    page.goto(f"{base_url}/")
    assert page.locator(".loader").is_hidden()
    assert page.locator(".home-title").is_visible()


# --- handscroll viewer -------------------------------------------------------------


def test_handscroll_opens_at_its_right_hand_end_and_moves_with_arrow_keys(make_page, base_url):
    page = make_page("en", width=1000)
    page.goto(f"{base_url}/w/npm-1194")
    page.wait_for_function(
        "(() => { const f = document.querySelector('.viewer-frame');"
        " return f.scrollWidth > f.clientWidth && f.scrollLeft > 0; })()"
    )
    assert page.evaluate(SCROLL_LEFT_OF_END) <= 2
    page.locator(".viewer-frame").focus()
    page.keyboard.press("ArrowLeft")
    page.wait_for_function(f"{SCROLL_LEFT_OF_END} > 50")


COUNT = "document.querySelector('.unroll-count').textContent"


def unroll_ready(page):
    page.wait_for_function("document.querySelector('.unroll').classList.contains('is-stepping')")


def test_stepping_through_a_handscroll_moves_along_it(make_page, base_url):
    page = make_page("en", width=1000)
    page.goto(f"{base_url}/w/npm-3")
    unroll_ready(page)
    assert page.inner_text(".unroll-count") == "Part 1 of 14"
    assert page.locator(".unroll-part.is-current").count() == 1
    assert page.is_disabled("[data-unroll=prev]")
    start = page.evaluate("document.querySelector('.viewer-frame').scrollLeft")
    for _ in range(3):
        page.click("[data-unroll=next]")
    page.wait_for_function(f"{COUNT} === 'Part 4 of 14'")
    assert "The father fell" in page.inner_text(".unroll-part.is-current")
    # unrolling moves left along the scroll, and the frame marks the part
    page.wait_for_function(f"document.querySelector('.viewer-frame').scrollLeft < {start} - 1000")
    assert page.evaluate("document.querySelector('.viewer-mark').style.width") == "3%"
    page.click("[data-unroll=prev]")
    page.wait_for_function(f"{COUNT} === 'Part 3 of 14'")
    assert page.errors == []


def test_moving_the_scroll_brings_up_the_part_in_view(make_page, base_url):
    page = make_page("en", width=1000)
    page.goto(f"{base_url}/w/npm-3")
    unroll_ready(page)
    # as a visitor would: take hold of the scroll, then move it to the middle of the draft's ending
    page.evaluate(
        "(() => { const f = document.querySelector('.viewer-frame');"
        " const c = f.querySelector('.viewer-canvas'); const img = c.querySelector('img');"
        " f.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));"
        " f.scrollLeft = c.offsetLeft + img.offsetWidth * (1 - 0.314) - f.clientWidth / 2; })()"
    )
    page.wait_for_function(f"{COUNT} === 'Part 5 of 14'")
    assert "Alas, alas" in page.inner_text(".unroll-part.is-current")


def test_handscroll_parts_read_as_a_list_without_javascript(make_page, base_url):
    page = make_page("en", script=False)
    page.goto(f"{base_url}/w/npm-3")
    assert page.locator(".unroll-controls").is_hidden()
    shown = page.locator(".unroll-part").evaluate_all("els => els.filter(e => e.offsetParent !== null).length")
    assert shown == 14


def test_work_page_reads_fully_without_javascript(make_page, base_url):
    page = make_page("en", script=False)
    page.goto(f"{base_url}/w/npm-1195")
    assert page.locator(".read-aloud").is_hidden()
    assert page.locator(".look-for li").count() == 4
    assert page.locator(".museum-text").is_visible()


# --- read aloud ----------------------------------------------------------------------


def read_aloud(page):
    page.click("#btn-read")
    page.wait_for_function(
        "document.getElementById('btn-read').getAttribute('aria-pressed') === 'false' && window.__spoken.length > 3",
        timeout=10_000,
    )
    return page.evaluate("window.__spoken")


def test_read_aloud_uses_ava_for_english_and_mandarin_for_chinese_inside_it(make_page, base_url):
    page = make_page("en", init=[FAKE_SPEECH])
    page.goto(f"{base_url}/w/npm-1195")
    spoken = read_aloud(page)
    assert spoken[0]["text"] == "Travelers Among Mountains and Streams"
    assert {s["voice"] for s in spoken if s["lang"].startswith("en")} == {"Ava (Premium)"}
    chinese = [s["text"] for s in spoken if s["lang"].startswith("zh")]
    assert "范寬" in chinese
    assert all(any("一" <= ch <= "鿿" for ch in text) for text in chinese)
    assert {s["voice"] for s in spoken if s["lang"].startswith("zh")} == {"Tingting"}
    # citation numbers are links on the page, never read out
    assert not any(s["text"].strip().replace(",", "").isdigit() for s in spoken)
    assert page.errors == []


def test_read_aloud_unrolls_a_handscroll_part_by_part(make_page, base_url):
    page = make_page("en", width=1000, init=[FAKE_SPEECH])
    page.goto(f"{base_url}/w/npm-3")
    unroll_ready(page)
    spoken = [s["text"] for s in read_aloud(page)]

    def first(prefix):
        return next(i for i, text in enumerate(spoken) if text.startswith(prefix))

    # title, then the introduction, then the parts in the order the scroll unrolls, then the rest
    assert spoken[0] == "Draft of a Requiem for My Nephew"
    assert first("Yan Zhenqing was a model") < first("Frontispiece") < first("The draft begins")
    assert first("The draft begins") < first("Wang Xuling's second note") < first("The crossed-out")
    # the scroll followed the reading to its last part
    assert page.inner_text(".unroll-count") == "Part 14 of 14"
    assert page.errors == []


def test_citation_numbers_link_to_their_sources(make_page, base_url):
    page = make_page("en", width=1280)
    page.goto(f"{base_url}/w/npm-1194")
    first = page.locator(".intro .cite a").first
    target = first.get_attribute("href")
    first.click()
    assert page.evaluate("location.hash") == target
    assert page.locator(f"{target}").is_visible()
    assert page.locator(".views li").count() == 2


def test_read_aloud_in_chinese_prefers_tingting(make_page, base_url):
    page = make_page("zh", init=[FAKE_SPEECH])
    page.goto(f"{base_url}/w/npm-47")
    spoken = read_aloud(page)
    assert {s["voice"] for s in spoken} == {"Tingting"}
    assert any("早春" in s["text"] for s in spoken)


def test_read_aloud_can_be_stopped(make_page, base_url):
    page = make_page("en", init=[FAKE_SPEECH])
    page.goto(f"{base_url}/w/npm-1195")
    page.click("#btn-read")
    assert page.get_attribute("#btn-read", "aria-pressed") == "true"
    page.click("#btn-read")
    assert page.get_attribute("#btn-read", "aria-pressed") == "false"
    assert page.locator(".is-reading").count() == 0


def test_browser_without_speech_says_so(make_page, base_url):
    no_speech = "delete window.speechSynthesis; window.SpeechSynthesisUtterance = undefined;"
    page = make_page("en", init=[no_speech])
    page.goto(f"{base_url}/w/npm-1195")
    page.click("#btn-read")
    assert "cannot read aloud" in page.inner_text("#read-status")


# --- the site built as plain files, as GitHub Pages serves it ------------------------------

SITE_BASE = "/creativityInnovation/"


@pytest.fixture(scope="module")
def built_site(tmp_path_factory):
    from scripts.build_site import build, preview_server

    out = tmp_path_factory.mktemp("site")
    build(out, SITE_BASE)
    server = preview_server(out, SITE_BASE, port=0, quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}{SITE_BASE}"
    server.shutdown()


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_built_site_opens_in_the_browsers_language_with_the_loading_screen(make_page, built_site, lang):
    page = make_page(lang, width=1280, csp=True)
    page.goto(built_site, wait_until="commit")
    page.wait_for_url(f"{built_site}{lang}/", wait_until="domcontentloaded")
    assert page.evaluate(LOADING)
    settle(page)
    assert page.locator(".home-title").is_visible()
    assert page.errors == []


def test_built_site_without_javascript_opens_in_chinese(make_page, built_site):
    page = make_page("en", script=False)
    page.goto(built_site)
    page.wait_for_url(f"{built_site}zh/")
    assert page.locator(".home-title").is_visible()


def test_built_site_works_like_the_app(make_page, built_site):
    page = make_page("en", width=1280, csp=True)
    page.goto(f"{built_site}en/")
    settle(page)
    page.click(".site-nav a[href$='/en/gallery/']")
    page.click(".filters a[href$='/en/gallery/calligraphy/']")
    page.wait_for_url(f"{built_site}en/gallery/calligraphy/")
    assert page.locator("li.card").count() < len(list((ROOT / "data" / "works").glob("*.json")))
    page.click(".card-link >> nth=0")
    page.wait_for_url(re.compile(r".*/en/w/[a-z]+-\d+/$"))
    work = page.url
    assert page.evaluate("document.querySelector('.viewer-image').decode().then(() => 1)") == 1
    page.click(".lang-switch a[lang='zh']")
    page.wait_for_url(work.replace("/en/", "/zh/"))
    page.click(".site-nav a[href$='/zh/']")
    page.wait_for_url(f"{built_site}zh/")
    assert not page.evaluate(LOADING)  # back from another page of the site
    assert page.errors == []  # nothing broken, and nothing the page's own policy refused


def test_built_site_greets_visitors_from_other_sites_at_the_same_address(make_page, built_site):
    # On GitHub Pages, an account's sites share one address: name.github.io/<site>/.
    page = make_page("en", width=1280)
    page.goto(built_site.replace(SITE_BASE, "/another-site/"))
    page.evaluate("url => { window.location.href = url; }", f"{built_site}en/")
    page.wait_for_url(f"{built_site}en/", wait_until="domcontentloaded")
    assert page.evaluate(LOADING)


def test_built_site_answers_a_wrong_address_with_its_own_page(make_page, built_site):
    page = make_page("en", csp=True)
    response = page.goto(f"{built_site}en/w/nope/")
    assert response.status == 404
    assert page.locator("h1").inner_text() == i18n.t("not_found_title", "zh")
    assert page.errors == []
