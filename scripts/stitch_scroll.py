"""Join a Taipei handscroll's section photographs into one image of the whole scroll.

Some scrolls are photographed only in overlapping sections, with no stitched image of
the whole. This joins those sections, in order, by finding where each overlaps the next,
and saves the result as the work's image (the museum's IIIF service, never its download
buttons). The work file is told to keep it (`image_choice.keep`) with a note saying it
was joined here, since the CC BY licence asks for changes to be shown.

python scripts/stitch_scroll.py npm-14714 PBO,PBN,...,PAV --thumb-at 77

LABELS are the endings of the museum's image labels, from the LEFT end of the scroll to
the RIGHT end. The museum lists a scroll's photographs from its end to its start, so
this is usually their order in the record; leave out photographs of the outer wrapper.
Joins over plain paper match almost equally well anywhere, so where the best match is
not clearly better than the usual step between photographs, the usual step is used.
Look at the result before keeping it.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageStat  # noqa: E402

from kanjian.importers import common  # noqa: E402
from kanjian.importers.npm import MANIFEST  # noqa: E402


def photograph(fetcher, canvases, label, height, keep_pct):
    service = canvases[label]["images"][0]["resource"]["service"]["@id"]
    raw = fetcher.bytes(f"{service}/pct:0,0,100,{keep_pct}/,{height}/0/default.jpg", timeout=120)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def difference(a, b, shift, dy):
    """Mean difference where b, placed `shift` px right of a's left edge and dy px down, overlaps a."""
    width = a.width - shift
    if width < a.width * 0.08:
        return float("inf")
    top, bottom = max(0, dy), min(a.height, b.height + dy)
    margin = int((bottom - top) * 0.1)  # the mount's edges at top and bottom do not help
    ra = a.crop((shift, top + margin, a.width, bottom - margin))
    rb = b.crop((0, top - dy + margin, width, bottom - dy - margin))
    return sum(ImageStat.Stat(ImageChops.difference(ra, rb)).mean) / 3


def best(a, b, shifts, dys):
    return min((difference(a, b, s, dy), s, dy) for s in shifts for dy in dys)


def stitch(record_id, labels, keep_pct=89.0, analysis_height=200, final_height=900):
    fetcher = common.Fetcher(pause=0.4)
    manifest = fetcher.json(MANIFEST.format(id=record_id, dep="P"))
    canvases = {c["label"][-3:]: c for c in manifest["sequences"][0]["canvases"]}
    small = [photograph(fetcher, canvases, label, analysis_height, keep_pct).convert("L") for label in labels]

    steps = []
    for a, b in zip(small, small[1:], strict=False):
        value, s, dy = best(a, b, range(int(a.width * 0.05), int(a.width * 0.95)), range(-4, 5))
        steps.append([s / a.width, dy / a.height, value])
    usual = sorted(step[0] for step in steps)[len(steps) // 2]
    for i, (fraction, _, value) in enumerate(steps):
        if abs(fraction - usual) > 0.06:
            a, b = small[i], small[i + 1]
            near = range(int(a.width * (usual - 0.04)), int(a.width * (usual + 0.04)) + 1)
            v2, s2, dy2 = best(a, b, near, range(-4, 5))
            if v2 - value < 1.2:  # nearly as good: the overlap is too plain to decide
                steps[i] = [s2 / a.width, dy2 / a.height, v2]
                print(f"{labels[i]}->{labels[i + 1]}: plain overlap, using the usual step")

    big = [photograph(fetcher, canvases, label, final_height, keep_pct) for label in labels]
    xs, ys = [0], [0]
    for i, (fraction, dy_fraction, _) in enumerate(steps):
        a, b = big[i].convert("L"), big[i + 1].convert("L")
        s0, dy0 = round(fraction * a.width), round(dy_fraction * a.height)
        _, s, dy = best(a, b, range(s0 - 6, s0 + 7), range(dy0 - 3, dy0 + 4))  # refine at full size
        xs.append(xs[-1] + s)
        ys.append(ys[-1] + dy)
    lowest = min(ys)
    ys = [y - lowest for y in ys]
    width = xs[-1] + big[-1].width
    height = max(y + im.height for y, im in zip(ys, big, strict=True))
    canvas = Image.new("RGB", (width, height), "white")
    for x, y, im in reversed(
        list(zip(xs, ys, big, strict=True))
    ):  # each photograph's left part lies over its neighbour
        canvas.paste(im, (x, y))
    top, bottom = max(ys), min(y + im.height for y, im in zip(ys, big, strict=True))
    return canvas.crop((0, top, width, bottom))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("work", help="the work's id, e.g. npm-14714")
    parser.add_argument("labels", help="comma-separated label endings, left end of the scroll first")
    parser.add_argument("--keep-pct", type=float, default=89.0, help="percent of each photo's height to keep")
    parser.add_argument("--height", type=int, default=900, help="height to fetch each photograph at")
    parser.add_argument("--thumb-at", type=float, help="centre the gallery thumbnail here (percent from the left)")
    parser.add_argument("--max-side", type=int, default=common.HANDSCROLL_SIDE, help="longest side of the image")
    args = parser.parse_args()

    labels = args.labels.split(",")
    image = stitch(args.work.split("-", 1)[1], labels, args.keep_pct, final_height=args.height)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    common.HANDSCROLL_SIDE = args.max_side  # a very long scroll may need more width to keep its height
    saved = common.save_image(buffer.getvalue(), args.work, fmt="handscroll", thumb_at=args.thumb_at)

    path = common.work_path(args.work)
    work = json.loads(path.read_text(encoding="utf-8"))
    work["image"] = saved
    work["editorial"]["image_choice"] = {
        "keep": True,
        "note": f"Joined by Kànjiàn from {len(labels)} of the museum's section photographs, "
        "taken in order along the scroll; the joins are ours.",
        "joined_from": labels,
    }
    path.write_text(json.dumps(work, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"saved {saved['src']} ({saved['width']} x {saved['height']}) and updated {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
