# Kànjiàn 看见 (prototype)

An introduction to Chinese painting and calligraphy, in Chinese and English.
The site shows masterpieces from the open collections of three museums, grouped
by dynasty.

Visitors arrive on a **home screen**: a hanging scroll on the wall, a few works to begin
with, the dynasties from the Tang to the Qing, how to look at Chinese painting, and why
the site was made. When they arrive from elsewhere, a short **loading screen** comes
first: a seal is stamped, then the screen unrolls away from right to left like a
handscroll (briefly and without movement for visitors who ask for reduced motion, and
never without JavaScript). The **gallery** lists every work by dynasty. The About page
starts with why the site was made. Each work page has:

- the image, with handscrolls unrolling from right to left as real ones do;
- for a handscroll, its **parts in the order it is unrolled**: frontispiece, the work
  itself stretch by stretch, the colophons after it. Step through them and the scroll
  moves to each part and frames it; drag the scroll and the notes follow; Read aloud
  goes through them one by one, moving the scroll as it reads;
- a short **introduction** and **things to look for**, drafted with AI help, every
  sentence citing its sources and checked against them, and labelled as not yet
  reviewed by a curator;
- **what critics and historians say**: named scholars paraphrased, traditional critics
  and inscriptions quoted, each with its source;
- the **museum's own text** and catalogue details, quoted with their source and licence;
- a **Read aloud** button (Ava for English and Tingting for Chinese, when installed).

## Run it

```sh
make setup    # once: creates .venv and installs everything
make run      # http://127.0.0.1:8000
make phone    # also open it from a phone on the same Wi-Fi
```

Pages: `/` the home screen · `/gallery` every work (`?category=painting` or
`calligraphy`) · `/w/<id>` a work, e.g. `/w/npm-1195` · `/about` why the site was made,
sources and licences · `/api/works` JSON. Old gallery links (`/?category=…`) redirect
to `/gallery`.

The painting on the home screen and the works to begin with are set at the top of
`app.py` (`HOME_HERO`, `HOME_FEATURED`).

## Online, for demos

The site is on GitHub Pages: **https://liisahambazaza.github.io/creativityInnovation/**.
Every push to `main` that passes all the checks publishes it again (the `site` job in
`.github/workflows/check.yml`).

GitHub Pages serves only plain files, so `scripts/build_site.py` has the app write out
every page: each one twice, in Chinese under `zh/` and in English under `en/`, with the
gallery's filters as pages of their own (`gallery/painting/`). The front door picks the
language from the browser as the app does, with a few lines of script
(`static/js/choose-language.js`; without scripts it opens in Chinese, the app's
default). The app's security headers go into each page as `<meta>` tags. The JSON API
is only in the app.

```sh
make site     # build it as GitHub Pages serves it, and preview it: http://127.0.0.1:8001/creativityInnovation/
```

## Where the art comes from

| Museum | How | Licence |
| --- | --- | --- |
| National Palace Museum, Taipei | open-data site and its IIIF image service | CC BY 4.0: the credit line the museum asks for is shown with each image |
| The Metropolitan Museum of Art | Open Access API | CC0 |
| The Cleveland Museum of Art | Open Access API | CC0 |

The Palace Museum in **Beijing** is not included: its digital collection is for
personal study only, and reuse or automated collection needs written permission.

## Adding works

Find a work's number in the museum's collection, then import it:

```sh
make search SOURCE=npm Q=早春圖                 # Taipei: prints numbers like 47:P
make search SOURCE=cma Q="bamboo"               # Cleveland: accession numbers
make add SOURCE=npm IDS="47 1195"               # Taipei record numbers
make add SOURCE=met IDS=45636                   # Met object IDs
make add SOURCE=cma IDS=1953.126                # Cleveland accession numbers
make refresh                                    # re-import everything already here
make collection                                 # list works and anything still missing
```

Each work is one file, `data/works/<museum>-<number>.json`, with its images in
`static/img/works/`. The importer writes the museum's data; the `editorial` block is
ours and is never overwritten by an import:

| `editorial` field | What it is |
| --- | --- |
| `intro`, `look_for` | lists of statements: `zh`, `en` and `sources` (the keys of the sources that support it) |
| `views` | what named critics and historians said: `who`, `about`, the paraphrase (`zh`, `en`), an optional short `quote`, and `sources` |
| `sections` | a handscroll's parts, right to left: a sourced `title`, sourced `text` statements, and `at`, where the part lies as `[start, end]` in percent of the image's width from its right-hand end. A part the photograph leaves out has no `at` |
| `sources` | each source by key: `kind` (`museum`, `museum_essay`, `inscription`, `scholarship`, `encyclopedia`), `title`, `url`, `accessed`. Built in: `museum` (the work's own record) and `image` (visible in the image) |
| `checked` | `on`: the date every statement was last checked against its sources; `sections_on`: the same for the scroll's parts, when they were checked later |
| `alt` | the image description (`zh` and `en`) |
| `overrides` | corrections or translations of museum fields (`title`, `artist`, `date`, `period`, `year`, …) |
| `image_choice` | which image to use: `canvas` (a Taipei image label), `region` (`pct:x,y,w,h`), `crop`, or `keep: true`; `thumb_at` centres a wide thumbnail (percent from the left); `joined_from` lists the section photographs a joined image was made from |
| `status` | `ai_draft` until a person has reviewed the text |

**Every statement must cite a source, and the text must be marked as checked.**
`make collection` (and so `make check` and the commit hook) fails otherwise. The
procedure for writing and checking introductions is in `CLAUDE.md`. On the page, each
sentence links to its numbered source.

The site picks up changes without a restart. `make collection` warns about any work
that still lacks an introduction or image description in either language.

Some Taipei scrolls are photographed only in overlapping sections. `scripts/stitch_scroll.py`
joins those photographs (through the museum's IIIF service) into one image of the whole
scroll, keeps it with a note saying it was joined here, and records the photographs used.
The Cold Food Observance and Huaisu's Autobiography were made this way:

```sh
python scripts/stitch_scroll.py npm-14714 PBO,PBN,…,PAV --thumb-at 77
python scripts/stitch_scroll.py npm-14901 PBP,PBO,…,PAA --height 660 --max-side 26000 --thumb-at 55
```

(the full lists of photographs are in each work's `image_choice.joined_from`).

## Check it

```sh
make check    # code style, the collection check, and all tests (including real-browser tests)
make fast     # the same without the browser tests (a few seconds)
make hooks    # run `make fast` before every git commit
```

The browser tests use the Google Chrome already installed on this Mac. They run the
axe checker on every page, check that nothing scrolls sideways on a phone, that the
loading screen shows on arrival and clears (and is skipped coming back, on a click,
and without JavaScript), that handscrolls open at their right-hand end, step through
a scroll's parts and drag it, and drive Read aloud with a stand-in voice. They also
open the site built for GitHub Pages, check that it picks the browser's language and
links up like the app, and that nothing breaks its security policy; the other tests
check every link and page it builds.
The importer tests run offline against saved copies of real museum responses in
`tests/fixtures/`. GitHub Actions runs `make check` on every push.

## Where things are

| Path | What it holds |
| --- | --- |
| `app.py` | the web app (Flask): home screen, gallery, work pages, language choice, JSON API |
| `kanjian/works.py` | loads and checks `data/works/*.json` |
| `kanjian/importers/` | one importer per museum, plus the `search` / `add` / `refresh` command line |
| `kanjian/museums.py` | the museums, their licences and credit lines |
| `kanjian/periods.py` | dynasties, their dates, and how to recognise them in museum records |
| `kanjian/i18n.py` | every piece of interface text, in Chinese and English |
| `templates/`, `static/` | pages, stylesheet, scripts (`boot.js` decides on the loading screen before the page is drawn; `kanjian.js` does the rest; `choose-language.js` is the GitHub Pages front door), images |
| `scripts/` | `check.py` runs every check, `build_site.py` builds the site for GitHub Pages, `stitch_scroll.py` joins a scroll's section photographs |
| `tests/` | the collection, the importers, pages and API, translations, real-browser tests |
