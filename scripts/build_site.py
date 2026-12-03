"""Build Kànjiàn as plain files, for GitHub Pages or any other static host.

python scripts/build_site.py --base /creativityInnovation/           into _site/
python scripts/build_site.py --base /creativityInnovation/ --serve   and preview it here

The app renders every page itself, twice: in Chinese under zh/ and in English under
en/, since a static host cannot pick the language from the browser the way the app
does. The front door (index.html) does that instead, and the gallery's filters become
pages of their own (gallery/painting/). A static host cannot send the app's security
headers either, so each page carries them as <meta> tags. There is no JSON API.

--base is the path the site is served from: /<repository>/ for a GitHub Pages project
site, or / at the root of a domain.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import shutil
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from flask import Flask, g, make_response, render_template  # noqa: E402

from app import create_app  # noqa: E402
from kanjian.works import CATEGORIES, LANGS  # noqa: E402

DEFAULT_OUT = ROOT / "_site"
PREVIEW_PORT = 8001
# Left in every build, so a later build knows the folder is its own to replace.
# (GitHub Pages leaves out files whose names start with a dot.)
MARKER = ".kanjian-site"


def site_root(base: str) -> str:
    """The site's root path, with slashes at both ends: '/creativityInnovation/', or '/'."""
    inner = base.strip("/")
    return f"/{inner}/" if inner else "/"


def address(endpoint: str, values: dict, lang: str) -> str:
    """Where a page is in the built site, from its root: 'en/w/npm-1195/'."""
    values = dict(values)
    if endpoint == "home":
        path = ""
    elif endpoint == "gallery":
        category = values.pop("category", None)
        path = f"gallery/{category}/" if category else "gallery/"
    elif endpoint == "about":
        path = "about/"
    elif endpoint == "work":
        path = f"w/{values.pop('work_id')}/"
    else:
        raise ValueError(f"the built site has no page for {endpoint!r}")
    if values:
        raise ValueError(f"the built site cannot keep {sorted(values)} in a link to {endpoint!r}")
    return f"{lang}/{path}"


def link_to_built_pages(app: Flask, root: str) -> None:
    """Point the app's links at the built pages: url_for('work', work_id='npm-1195')
    gives /creativityInnovation/en/w/npm-1195/, in the page's own language or the one
    asked for with lang=. Static files are found under the site's root."""

    def url_for(endpoint, *, _anchor=None, _method=None, _scheme=None, _external=None, **values):
        if _method or _scheme or _external:
            raise ValueError("the built site only links within itself")
        lang = values.pop("lang", None) or g.lang
        if endpoint == "static":
            url = root + "static/" + values.pop("filename")
            if values:
                raise ValueError(f"the built site cannot keep {sorted(values)} in a link to a file")
        else:
            url = root + address(endpoint, values, lang)
        return url + (f"#{_anchor}" if _anchor else "")

    app.url_for = url_for  # what flask.url_for() calls
    app.jinja_env.globals["url_for"] = url_for  # what the templates call


def with_headers_as_meta(page: str, headers) -> str:
    """Put the app's security headers into the page, since a static host cannot send them."""
    rules = [rule.strip() for rule in headers["Content-Security-Policy"].split(";")]
    # frame-ancestors only works as a header; browsers complain about it in a <meta>.
    policy = "; ".join(rule for rule in rules if rule and not rule.startswith("frame-ancestors"))
    tags = f'\n  <meta http-equiv="Content-Security-Policy" content="{policy}">'
    if "Referrer-Policy" in headers:
        tags += f'\n  <meta name="referrer" content="{headers["Referrer-Policy"]}">'
    charset = '<meta charset="utf-8">'
    if charset not in page:
        raise ValueError("the page has no <meta charset> to put its policy after")
    return page.replace(charset, charset + tags, 1)


def front_door():
    response = make_response(render_template("choose_language.html"))
    # Sent on without a referrer, the page in the chosen language knows the visitor has
    # just arrived, and shows its loading screen (static/js/boot.js).
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def build(out: Path = DEFAULT_OUT, base: str = "/", data_dir: Path | None = None, static_dir: Path | None = None):
    """Write every page and static file into OUT, replacing an earlier build there.
    Returns the pages written, as paths from the site's root."""
    out, root = Path(out), site_root(base)
    if out.exists() and any(out.iterdir()) and not (out / MARKER).exists():
        raise ValueError(f"{out} has files in it that were not built here; choose an empty or new folder")

    app = create_app(data_dir=data_dir, static_dir=static_dir)
    link_to_built_pages(app, root)
    app.add_url_rule("/front-door", "front_door", front_door)
    works = app.extensions["kanjian_collection"].get().works
    pages = [
        ("home", {}),
        ("gallery", {}),
        *(("gallery", {"category": category}) for category in CATEGORIES),
        ("about", {}),
        *(("work", {"work_id": work["id"]}) for work in works),
    ]

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("Built by scripts/build_site.py, which replaces this folder.\n", encoding="utf-8")

    # No cookies: the front door and the not-found page are written in the language the
    # app uses for a visitor whose language it does not know.
    client = app.test_client(use_cookies=False)
    written = []

    def save(path: str, response, status: int = 200) -> None:
        if response.status_code != status:
            raise RuntimeError(f"{path}: the app answered {response.status_code}, not {status}")
        file = out / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(with_headers_as_meta(response.get_data(as_text=True), response.headers), encoding="utf-8")
        written.append(path)

    for lang in LANGS:
        for endpoint, values in pages:
            with app.test_request_context():
                url = Flask.url_for(app, endpoint, **values, lang=lang)  # the app's own address for it
            save(address(endpoint, values, lang) + "index.html", client.get(url))
    save("index.html", client.get("/front-door"))
    save("404.html", client.get("/no-such-page"), status=404)
    shutil.copytree(app.static_folder, out / "static", ignore=shutil.ignore_patterns(".*"))
    return written


class Preview(http.server.SimpleHTTPRequestHandler):
    """Serve a built site from its root path the way GitHub Pages does: a folder gives
    its index.html, and anything missing gets the site's 404.html."""

    def __init__(self, *args, site: Path, root: str, quiet: bool = False, **kwargs):
        self.site, self.root, self.quiet = site, root, quiet
        super().__init__(*args, directory=str(site), **kwargs)

    def translate_path(self, path):
        clean = urllib.parse.urlsplit(path).path
        if clean + "/" == self.root:
            return str(self.site)  # a folder asked for without its slash: send_head adds it
        if not clean.startswith(self.root):
            return str(self.site / "no-such-file")
        return super().translate_path("/" + path[len(self.root) :])

    def list_directory(self, path):
        self.send_error(404)  # GitHub Pages never lists a folder

    def send_error(self, code, message=None, explain=None):
        page = self.site / "404.html"
        if code != 404 or not page.is_file():
            return super().send_error(code, message, explain)
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, format, *args):
        if not self.quiet:
            super().log_message(format, *args)


def preview_server(site: Path, base: str = "/", port: int = PREVIEW_PORT, quiet: bool = False):
    handler = functools.partial(Preview, site=Path(site), root=site_root(base), quiet=quiet)
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="/", help="the path the site is served from (default: /)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="the folder to build it in (default: _site)")
    parser.add_argument("--serve", action="store_true", help="then preview it on this computer")
    parser.add_argument("--port", type=int, default=PREVIEW_PORT, help=f"for --serve (default: {PREVIEW_PORT})")
    args = parser.parse_args()

    root = site_root(args.base)
    try:
        pages = build(args.out, root)
    except ValueError as problem:
        print(f"Not built: {problem}", file=sys.stderr)
        return 1
    print(f"Built {len(pages)} pages into {args.out}, for a site at {root}")
    if args.serve:
        server = preview_server(args.out, root, args.port)
        print(f"Preview: http://127.0.0.1:{args.port}{root}  (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
