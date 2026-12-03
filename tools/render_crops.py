#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Re-render selected crop images with a colour-aware ink mask.

detect_overlay.render_block() paints only near-neutral white pixels, so any
subtitle word that is coloured (a highlighted interval name, a red warning, a
green effect label) is erased and reaches the translator as a blank gap.  The
model then answers with a placeholder such as "[00]" and the SRT ships with a
hole in it.

This tool rebuilds the same crops for selected segments while keeping the
original pixel colours of the coloured glyphs.  Everything else (badge block
on top, subtitle block below, 20px gap, 6px padding) stays byte-compatible
with detect_overlay.py, so the images can be dropped back into the crops
folder and sent to the translator as usual.

Usage:
    python render_crops.py --video in.mp4 --segments work/ov2/segments.json \
        --out work/ov2/crops --prefix w4 --names w4_002,w4_003,w4_016 \
        --exclude 0,0,900,300
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect_subtitle as ds


def row_bands(boxes, hm):
    """Vertical bands that the glyph rows of a block occupy."""
    if not boxes:
        return []
    rows = []
    for b in sorted(boxes, key=lambda z: z[1]):
        placed = False
        for r in rows:
            if b[1] <= r[1] + 0.35 * hm and b[1] + b[3] >= r[0] - 0.35 * hm:
                r[0] = min(r[0], b[1])
                r[1] = max(r[1], b[1] + b[3])
                placed = True
                break
        if not placed:
            rows.append([b[1], b[1] + b[3]])
    return [(a - 0.30 * hm, c + 0.30 * hm) for a, c in rows]


def find_colored(frame, bands, hm, sat_bright=140, sat_delta=40):
    """Coloured glyph components that share a text row with the white text.

    The search runs across the full frame width: the coloured half of a
    subtitle line can start far to the left of the white half (the orange
    key phrase sits before the white "もってきます" of the same line), so a
    region limited to the white components would cut it away again.
    """
    H, W = frame.shape[:2]
    mx = frame.max(axis=2).astype(np.int16)
    mn = frame.min(axis=2).astype(np.int16)
    col = ((mx >= sat_bright) & ((mx - mn) >= sat_delta)).astype(np.uint8)
    k = max(3, int(round(hm * 0.22)) | 1)
    ker = np.ones((k, k), np.uint8)
    out = []
    for a, c in bands:
        y0 = max(0, int(a))
        y1 = min(H, int(c) + 1)
        if y1 - y0 < 5:
            continue
        strip = col[y0:y1]
        if not strip.any():
            continue
        # stroke fragments of one glyph are merged before the components are
        # measured, otherwise a kanji like 五 breaks into four small pieces
        dil = cv2.dilate(strip, ker)
        num, lab, stats, _ = cv2.connectedComponentsWithStats(dil, 8)
        for i in range(1, num):
            x, y, w, h, area = stats[i]
            if h < 0.30 * hm or h > 2.2 * hm:
                continue
            if w < 3 or w > 20.0 * hm:
                continue
            gy0, gy1 = y0 + y, y0 + y + h
            ov = min(gy1, c) - max(gy0, a)
            if ov < 0.6 * h:
                continue
            own = (lab == i) & (strip > 0)
            ys, xs = np.nonzero(own)
            if len(xs) == 0:
                continue
            x0c, x1c = int(xs.min()), int(xs.max()) + 1
            y0c, y1c = int(ys.min()), int(ys.max()) + 1
            # a solid plate (the blue chapter card, a coloured DAW bar) is not
            # glyphs; real text keeps a low fill ratio inside its box
            if own.sum() / float((x1c - x0c) * (y1c - y0c)) > 0.80:
                continue
            out.append((x0c, y0c + y0, x1c - x0c, y1c - y0c,
                        own[y0c:y1c, x0c:x1c], y0))
    return out


def thin_bars(wm, max_h=28, min_w=14, min_area=20, max_w=320):
    """Horizontal bar components: the long vowel mark, the kanji one, ...

    detect_overlay keeps only components that are at least 28 px tall, so a
    glyph like the long vowel mark is dropped from the component list.  That
    splits the text run in two, the leading fragment is shorter than
    ``--min-comps`` and disappears, and the crop starts in the middle of a
    word.  These bars are collected separately and stitched back in.

    A long vowel mark is a solid bar, so its fill ratio is close to 1.0 --
    the upper limit only rules out the odd blob, not the bar itself.
    """
    count, _, stats, _ = cv2.connectedComponentsWithStats(wm, 8)
    out = []
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if h > max_h or h < 5 or w < min_w or w > max_w or area < min_area:
            continue
        if w < 2.2 * h:
            continue
        fill = area / float(max(1, w * h))
        if fill < 0.12 or fill > 0.995:
            continue
        out.append((int(x), int(y), int(w), int(h)))
    return out


def build_rows(boxes, bars):
    """Group components into text lines; a thin bar joins the line it sits in."""
    rows = []
    for b in sorted(boxes, key=lambda z: z[1] + z[3]):
        bottom = b[1] + b[3]
        best, bestd = None, None
        for r in rows:
            d = abs(bottom - r["bottom"])
            if d <= max(3.0, 0.35 * max(b[3], r["h"])) and (bestd is None or d < bestd):
                best, bestd = r, d
        if best is None:
            rows.append({"bottom": bottom, "h": b[3], "top": b[1],
                         "boxes": [b], "bars": []})
        else:
            best["boxes"].append(b)
            best["bottom"] = max(best["bottom"], bottom)
            best["h"] = max(best["h"], b[3])
            best["top"] = min(best["top"], b[1])
    for t in bars:
        cy = t[1] + t[3] / 2.0
        best, bestd = None, None
        for r in rows:
            if r["top"] - 0.45 * r["h"] <= cy <= r["bottom"] + 0.45 * r["h"]:
                d = abs(cy - (r["top"] + r["bottom"]) / 2.0)
                if bestd is None or d < bestd:
                    best, bestd = r, d
        if best is not None:
            best["bars"].append(t)
    return rows


def expand_body(rows, seed, span_mul=3.0):
    """The whole text line the seed belongs to.

    A subtitle line is one continuous run of text, but the detector splits it
    wherever the gap between two glyphs is wider than 0.8 glyph heights.  A
    full width parenthesis does exactly that: its left half is empty, so the
    gap in front of it is more than a glyph wide and the tail of the line
    ends up in a different chain.  Walking the whole line instead of one chain
    keeps such tails and the leading characters the height filter dropped.
    """
    seeds = set(seed)
    out = []
    for r in rows:
        row_boxes = r["boxes"]
        seed_boxes = [b for b in row_boxes if b in seeds]
        if not seed_boxes:
            continue
        shs = sorted(b[3] for b in seed_boxes)
        hm = float(shs[len(shs) // 2]) or 1.0
        sx0 = min(b[0] for b in seed_boxes)
        sx1 = max(b[0] + b[2] for b in seed_boxes)
        limit = span_mul * hm
        for b in row_boxes:
            if b in seeds:
                out.append(b)
                continue
            if b[0] < sx0 - limit or b[0] + b[2] > sx1 + limit:
                continue
            if b[3] < 0.45 * hm:
                continue
            out.append(b)
        for t in r["bars"]:
            if sx0 - limit <= t[0] and t[0] + t[2] <= sx1 + limit:
                out.append(t)
    return out


def render_block_color(frame, boxes, pad=6, color=True):
    """Ink of the given components on a black canvas.

    ``color=True`` keeps the original pixels of coloured glyphs so that a
    highlighted word reaches the translator instead of a blank hole.
    """
    if not boxes:
        return None
    wm = ds.white_mask(frame, 235, 26)
    wx0 = min(b[0] for b in boxes)
    wy0 = min(b[1] for b in boxes)
    wx1 = max(b[0] + b[2] for b in boxes)
    wy1 = max(b[1] + b[3] for b in boxes)

    x0, y0, x1, y1 = wx0, wy0, wx1, wy1
    colored = []
    if color:
        hs = sorted(b[3] for b in boxes)
        hm = float(hs[len(hs) // 2])
        colored = find_colored(frame, row_bands(boxes, hm), hm)
        for cx, cy, cw, ch, own, oy in colored:
            x0 = min(x0, cx)
            y0 = min(y0, cy)
            x1 = max(x1, cx + cw)
            y1 = max(y1, cy + ch)

    out = np.zeros((y1 - y0, x1 - x0, 3), np.uint8)
    # white ink: exactly like the original renderer, so nothing that used to
    # be legible can get lost by the colour pass
    out[wy0 - y0:wy1 - y0, wx0 - x0:wx1 - x0] = \
        np.where((wm[wy0:wy1, wx0:wx1] > 0)[:, :, None], (255, 255, 255), (0, 0, 0))
    for cx, cy, cw, ch, own, oy in colored:
        yy = cy - y0
        xx = cx - x0
        h_ = min(ch, out.shape[0] - yy)
        w_ = min(cw, out.shape[1] - xx)
        if h_ <= 0 or w_ <= 0:
            continue
        out[yy:yy + h_, xx:xx + w_][own[:h_, :w_]] = \
            frame[cy:cy + h_, cx:cx + w_][own[:h_, :w_]]
    if pad:
        out = cv2.copyMakeBorder(out, pad, pad, pad, pad,
                                 cv2.BORDER_CONSTANT, value=(0, 0, 0))
    return out


def stack(images, gap=8):
    """Stack blocks vertically on a black canvas, left aligned."""
    images = [im for im in images if im is not None and im.size]
    if not images:
        return None
    w = max(im.shape[1] for im in images)
    h = sum(im.shape[0] for im in images) + gap * (len(images) - 1)
    canvas = np.zeros((h, w, 3), np.uint8)
    y = 0
    for im in images:
        canvas[y:y + im.shape[0], 0:im.shape[1]] = im
        y += im.shape[0] + gap
    return canvas


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--out", required=True, help="crops folder")
    ap.add_argument("--prefix", default="sub")
    ap.add_argument("--names", default="", help="comma separated segment names")
    ap.add_argument("--exclude", default="0,0,900,300")
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--bright", type=int, default=235)
    ap.add_argument("--neutral", type=int, default=26)
    ap.add_argument("--min-h", type=int, default=28)
    ap.add_argument("--max-h", type=int, default=140)
    ap.add_argument("--min-w", type=int, default=1)
    ap.add_argument("--max-w", type=int, default=160)
    ap.add_argument("--min-area", type=int, default=60)
    ap.add_argument("--fill-lo", type=float, default=0.05)
    ap.add_argument("--fill-hi", type=float, default=0.92)
    args = ap.parse_args(argv)

    excl = tuple(int(v) for v in args.exclude.split(",")) if args.exclude else None

    ffmpeg = ds.find_ffmpeg(args.ffmpeg)
    info = ds.probe(ffmpeg, args.video)
    W, H = info["width"], info["height"]
    with open(args.segments, encoding="utf-8") as fh:
        payload = json.load(fh)
    segs = payload["segments"] if isinstance(payload, dict) else payload

    wanted = set(n.strip() for n in args.names.split(",") if n.strip())
    os.makedirs(args.out, exist_ok=True)

    for rec in segs:
        name = rec.get("name") or ("%s_%03d" % (args.prefix, rec["index"]))
        if wanted and name not in wanted:
            continue
        mid = (rec["start"] + rec["end"]) / 2.0
        idx = int(round(mid * args.fps))
        t = idx / float(args.fps)
        frame = ds.grab_frame(ffmpeg, args.video, (0, 0, W, H), t)
        if frame is None:
            print("[skip] no frame at %.3f for %s" % (t, name), file=sys.stderr)
            continue

        wm = ds.white_mask(frame, args.bright, args.neutral)
        allb = ds.glyph_components(wm, args.min_h, args.max_h, args.min_w,
                                   args.max_w, args.min_area, args.fill_lo,
                                   args.fill_hi)

        def inside(b):
            if not excl:
                return False
            x, y, w, h = b
            return x >= excl[0] and y >= excl[1] and x + w <= excl[2] \
                and y + h <= excl[3]

        badge = [b for b in allb if inside(b)]
        body = [b for b in allb if not inside(b)]
        bx = rec["box"]
        seed = [b for b in body
                if bx[0] - 30 <= b[0] and b[0] <= bx[2] + 30
                and bx[1] - 30 <= b[1] and b[1] <= bx[3] + 30]
        bars = [b for b in thin_bars(wm) if not inside(b)]
        rows = build_rows(body, bars)
        body = expand_body(rows, seed)

        blocks = []
        # the badge is white text on a coloured plate; only the white glyphs
        # are wanted, the plate itself would only add noise
        bimg = render_block_color(frame, badge, color=False)
        if bimg is not None:
            blocks.append(bimg)
        simg = render_block_color(frame, body, color=True)
        if simg is not None:
            blocks.append(simg)
        canvas = stack(blocks)
        if canvas is None:
            print("[skip] nothing to render for %s" % name, file=sys.stderr)
            continue
        path = os.path.join(args.out, "%s.png" % name)
        cv2.imwrite(path, canvas[:, :, ::-1])
        print("[ok] %s  t=%.3f  %dx%d  -> %s"
              % (name, t, canvas.shape[1], canvas.shape[0], path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
