#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Read the state of the Gemini composer's attachment chip row from a window shot.

Why this exists
---------------
Two failure modes bite when images are pasted into the Gemini composer:

1. A *broken* attachment (the browser never got readable bytes) renders as a
   red ( ! ) badge plus the file name in red.  Such a chip also keeps the send
   button grey, so the message never leaves the composer.
2. The chip's remove button ("x") is rendered *on hover only*, in the top-right
   corner of the tile.  Clicking anywhere else on the tile opens the full
   screen image preview instead of removing the chip - which used to make the
   cleanup loop look like "the attachment disappeared".

So this probe answers, from one screenshot:
  * how many chips are attached, and which of them are broken (red)?
  * where is the remove button of a given chip, in SCREEN coordinates?
  * where is the send arrow, and has it turned coloured (upload finished)?

Usage:
    python chip_state.py <window-shot.png> [--rect L,T,R,B] [--tpl xbtn_tpl.png]

`--rect` is the window rectangle in screen coordinates (as printed by
`ui.ps1 rect`); the window pixels of the screenshot are offset by it.
`--tpl` is the template of the "x" glyph; when given, the remove button of every
chip is located by template matching inside the chip's top-right corner.
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

DEFAULT_TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xbtn_tpl.png")
# The composer chip row sits in the lower part of the Gemini window.
DEFAULT_BAND = (742, 864)
# Fallback geometry of the remove button, relative to the tile's top-right
# corner (measured on the 1936x1048 maximised window).
X_DX = 25
X_DY = 21
WHITE = 242          # a pixel counts as white when every channel is >= this
# The Gemini navigation sidebar (conversation list) sits on the left of the
# window.  It shares the chip row's y range and contains light tiles and
# reddish text, so it must never be scanned for attachments.
SIDEBAR_X = 400


def runs_of(mask):
    out = []
    start = None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(mask) - 1))
    return out


def merge_spans(spans, gap=3):
    out = []
    for a, b in spans:
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def red_glyphs(rect):
    """Describe the red pixels of one chip tile.

    A *broken* attachment renders as a light grey placeholder whose file name
    is printed in red.  A healthy attachment shows the picture itself, and a
    picture may well contain red - but as thin colour bars, not as glyphs.

    So two independent measurements are needed to tell them apart:

      * ``glyphs`` - red components that are tall enough to be characters
        (>= 7 px at chip scale).  The red underline bars of a chord line are
        only 1-5 px tall and never count.
      * ``light`` - the median grey level of the tile.  A broken tile is a
        light grey placeholder, a subtitle crop is a black canvas.
      * ``run`` - the longest row of glyph shaped red components that share a
        baseline.  The file name of a failed upload is a row of characters;
        red artwork inside the picture is not.

    Returns (glyph_count, red_pixel_count, median_grey, longest_red_run).
    """
    if rect is None or rect.size == 0:
        return 0, 0, 0, 0
    bb = rect[:, :, 0].astype(int)
    gg = rect[:, :, 1].astype(int)
    rr = rect[:, :, 2].astype(int)
    red = ((rr > 150) & (gg < 110) & (bb < 110)).astype(np.uint8)
    red_px = int(red.sum())
    glyphs = 0
    boxes = []
    if red_px:
        n, _, stats, _ = cv2.connectedComponentsWithStats(red * 255, 8)
        for k in range(1, n):
            x, y, w, h, area = stats[k]
            if h >= 7 and area >= 10 and 0.30 <= w / float(h) <= 2.6:
                glyphs += 1
                boxes.append((x, y, w, h))
    gray = int(np.median(cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY)))
    return glyphs, red_px, gray, longest_red_run(boxes)


def longest_red_run(boxes):
    """Longest row of red components that share a baseline.

    A failed upload renders the file name in red, so the red pixels form a
    row of separate characters.  Red artwork that happens to be inside the
    picture - a maroon stroke in a subtitle crop - never does: the pieces are
    not glyph shaped or they do not sit on one line.
    """
    best = 0
    for i, (_, y1, _, h1) in enumerate(boxes):
        count = 1
        for j, (_, y2, _, h2) in enumerate(boxes):
            if j == i:
                continue
            top = max(y1, y2)
            bottom = min(y1 + h1, y2 + h2)
            if bottom - top <= 0:
                continue
            if (bottom - top) < 0.4 * min(h1, h2):
                continue
            count += 1
        if count > best:
            best = count
    return best


def is_broken(rect):
    """Decide whether a chip tile is a failed upload.

    A failed upload shows a light placeholder with the file name printed in
    red, so the red pixels form a text row.  A picture that legitimately
    contains red - this video's subtitle strokes include a dark maroon one -
    is zoomed into a square thumbnail by Gemini, which can turn a couple of
    blobs into glyph sized shapes, but never into a row of characters.
    """
    glyphs, red_px, gray, run = red_glyphs(rect)
    if glyphs < 1 or red_px < 25:
        return False, glyphs, red_px, gray
    if run >= 3:
        return True, glyphs, red_px, gray
    if gray >= 205:
        # a near white placeholder with any red in it is a failed upload
        return True, glyphs, red_px, gray
    return False, glyphs, red_px, gray


def find_x_buttons(im, chips, tpl, ox, oy):
    """Locate the remove button of every chip by template matching."""
    if tpl is None or tpl.size == 0:
        return
    h, w = tpl.shape[:2]
    for c in chips:
        # The white remove button splits the chip's own span, so the detected
        # right edge can sit ~30px left of the real one.  The search window
        # has to be wide enough to still contain the button.
        x0 = max(0, c["x1"] - 60)
        x1 = min(im.shape[1], c["x1"] + 40)
        y0 = max(0, c["top"] - 8)
        # The remove button sits ~29px below the chip top and its glyph is
        # ~10px tall, so a window of only 34px clipped the bottom of the
        # glyph and the match could never succeed.
        y1 = min(im.shape[0], c["top"] + 46)
        if x1 - x0 < w or y1 - y0 < h:
            continue
        region = im[y0:y1, x0:x1]
        res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(res)
        c["x_score"] = round(float(mx), 3)
        if mx >= 0.62:
            c["x_btn"] = [loc[0] + x0 + w // 2 + ox, loc[1] + y0 + h // 2 + oy]
            c["x_found"] = True
        else:
            c["x_found"] = False


def main():
    ap = argparse.ArgumentParser(description="state of the Gemini composer chips")
    ap.add_argument("shot")
    ap.add_argument("--rect", default="-8,-8,1928,1040",
                    help="window rect in screen coords: L,T,R,B")
    ap.add_argument("--band", default="", help="window y range of the chip row: Y0,Y1")
    ap.add_argument("--tpl", default=DEFAULT_TPL)
    ap.add_argument("--no-tpl", action="store_true")
    args = ap.parse_args()

    im = cv2.imread(args.shot)
    if im is None:
        print(json.dumps({"error": "cannot read image"}))
        return 1
    h, w = im.shape[:2]

    try:
        L, T = [int(v) for v in args.rect.split(",")][:2]
    except ValueError:
        L, T = 0, 0

    if args.band:
        y0, y1 = [int(v) for v in args.band.split(",")][:2]
    else:
        y0, y1 = DEFAULT_BAND
    y0 = max(0, min(y0, h - 1))
    y1 = max(y0 + 8, min(y1, h))

    band = im[y0:y1, :]
    # "not white" covers the grey tile background, dark thumbnails, red text
    # and the coloured scrollbar; the composer background stays white.
    mn = band.min(axis=2)
    mask = mn < WHITE
    col_hit = mask.sum(axis=0)
    thresh = max(6, int((y1 - y0) * 0.40))
    spans = merge_spans(runs_of(col_hit >= thresh))

    chips = []
    for a, b in spans:
        if b - a < 24:          # ignore window edges / scrollbar arrow slivers
            continue
        if a < SIDEBAR_X:      # the nav sidebar is not an attachment row
            continue
        sub = mask[:, a:b + 1]
        row_ratio = sub.sum(axis=1) / float(b - a + 1)
        rows = np.nonzero(row_ratio >= 0.5)[0]
        if rows.size == 0:
            continue
        top = int(rows[0]) + y0
        bottom = int(rows[-1]) + y0
        rect = im[top:bottom + 1, a:b + 1]
        # A broken attachment renders as a light grey placeholder whose file name
        # is printed in red; a healthy one shows the picture itself.  Two
        # independent signals have to agree, so a picture that legitimately
        # contains red - the chord rows of this very video carry red colour
        # bars 1-5 px tall - is never mistaken for a failed upload.
        broken, glyphs, red_px, gray = is_broken(rect)
        # Only the composer holds attachments, but the chat area scrolls right
        # through the same y range.  An attachment always shows its picture in
        # the upper half of the tile, and these subtitle crops are black, so a
        # real chip has near-black pixels there.  Chat content that lands in
        # the band - inline code pills, quoted text - is uniformly light and is
        # not an attachment.  The one light case is a failed upload, which is
        # caught by its red file name.
        thumb = cv2.cvtColor(rect, cv2.COLOR_BGR2GRAY)[:max(1, int(rect.shape[0] * 0.55))]
        thumb_p10 = int(np.percentile(thumb, 10))
        if thumb_p10 >= 200 and not (glyphs >= 1 and red_px >= 25):
            continue
        chips.append({
            "x0": a, "x1": b,
            "top": top, "bottom": bottom,
            "width": b - a + 1,
            "red_px": red_px,
            "red_glyphs": glyphs,
            "median_gray": gray,
            "thumb_p10": thumb_p10,
            "light_tile": gray > 100,
            "broken": broken,
            "x_btn": [b - X_DX + L, top + X_DY + T],
            "x_found": False,
            "center": [(a + b) // 2 + L, (top + bottom) // 2 + T],
        })

    tpl = None
    if not args.no_tpl and os.path.exists(args.tpl):
        tpl = cv2.imread(args.tpl)
    find_x_buttons(im, chips, tpl, L, T)

    broken = [c for c in chips if c["broken"]]
    good = [c for c in chips if not c["broken"]]
    # The chip row is clipped by the composer: when the last visible chip is
    # cut off by the right edge (it is much narrower than a full chip), more
    # chips are scrolled out of sight.
    clipped = bool(chips) and chips[-1]["width"] < 100

    # send arrow: turns coloured once every attachment finished uploading
    sx = int(0.7305 * w)
    sy = int(0.9065 * h)
    pad = 18
    arrow = im[max(0, sy - pad):sy + pad, max(0, sx - pad):sx + pad]
    if arrow.size:
        ab = arrow[:, :, 0].astype(int)
        ag = arrow[:, :, 1].astype(int)
        ar = arrow[:, :, 2].astype(int)
        colored = int(((np.maximum(np.maximum(ab, ag), ar) - np.minimum(np.minimum(ab, ag), ar)) > 45).sum())
    else:
        colored = 0

    out = {
        "chips": chips,
        "count": len(chips),
        "broken_count": len(broken),
        "good_count": len(good),
        "red_px": sum(c["red_px"] for c in chips),
        "clipped": clipped,
        "send": [sx + L, sy + T],
        "arrow_colored": colored > 25,
        "band": [y0, y1],
        "image": [w, h],
    }
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
