#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Locate the Gemini reply "copy" button inside a full-screen screenshot.

Why a template and not a fixed coordinate: the button sits at a different
height for every reply (it follows the reply text), and the chat column
moves with the window size. Template matching survives both.

The template was captured from a Gemini reply action row:

    [thumbs up] [thumbs down] [regenerate] [COPY] [more]

so the copy button is the 4th icon - two overlapping rounded squares.

Usage:
    python findcopy.py --shot C:\\tmp\\chrome.png
    python findcopy.py --shot C:\\tmp\\chrome.png --min-score 0.55
    python findcopy.py --shot C:\\tmp\\chrome.png --region 380,300,900,1000

Output (one line):
    screen_x screen_y score match_w match_h

`screen_x/screen_y` is the pixel centre of the button in the screenshot, i.e.
exactly what ui.ps1 -Action click wants.
"""

import argparse
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEMPLATE = os.path.join(HERE, "copybtn_tpl.png")

# The template was captured on a 1280x720 capture; a live desktop capture is
# usually 1920x1080 (1.5x). Search a few scales so one template works on both.
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)


def find_all(shot, template, region=None):
    """Return list of (score, cx, cy, w, h) for every match above the floor."""
    img = cv2.imread(shot, cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit("cannot read shot: %s" % shot)
    tpl = cv2.imread(template, cv2.IMREAD_COLOR)
    if tpl is None:
        raise SystemExit("cannot read template: %s" % template)

    off_x, off_y = 0, 0
    if region:
        x0, y0, x1, y1 = region
        x0 = max(0, min(x0, img.shape[1]))
        x1 = max(0, min(x1, img.shape[1]))
        y0 = max(0, min(y0, img.shape[0]))
        y1 = max(0, min(y1, img.shape[0]))
        img = img[y0:y1, x0:x1]
        off_x, off_y = x0, y0

    hits = []
    for s in SCALES:
        t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        if t.shape[0] > img.shape[0] or t.shape[1] > img.shape[1]:
            continue
        res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
        ys, xs = np.where(res >= 0.45)
        for x, y in zip(xs, ys):
            score = float(res[y, x])
            h, w = t.shape[:2]
            hits.append((score, int(x + off_x + w // 2), int(y + off_y + h // 2), w, h))
    return hits


def main():
    ap = argparse.ArgumentParser(description="find the Gemini reply copy button")
    ap.add_argument("--shot", required=True, help="full-screen screenshot (png)")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE)
    ap.add_argument("--min-score", type=float, default=0.62)
    ap.add_argument("--region", default="", help="x0,y0,x1,y1 search window")
    ap.add_argument("--all", action="store_true", help="print every match, not just the lowest one")
    args = ap.parse_args()

    region = None
    if args.region:
        try:
            region = [int(v) for v in args.region.split(",")]
        except ValueError:
            raise SystemExit("--region must be x0,y0,x1,y1")

    hits = [h for h in find_all(args.shot, args.template, region) if h[0] >= args.min_score]
    if not hits:
        print("NOBUTTON: no copy button found (min-score %.2f)" % args.min_score)
        sys.exit(2)

    if args.all:
        for score, cx, cy, w, h in sorted(hits, key=lambda t: -t[0]):
            print("%d %d %.4f %d %d" % (cx, cy, score, w, h))
        return

    # The reply we want is the newest one, and its action row is the lowest
    # one on screen. Among equally-scoring hits, take the largest y.
    best = max(hits, key=lambda t: (t[2], t[0]))
    score, cx, cy, w, h = best
    print("%d %d %.4f %d %d" % (cx, cy, score, w, h))


if __name__ == "__main__":
    main()
