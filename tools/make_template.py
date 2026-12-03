#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Build / refresh the Gemini "copy" button template.

Two modes:

  build   --shot SHOT --box X,Y,W,H
          Crop a box out of a screenshot by hand. Use this the first time,
          or whenever Gemini changes its UI.

  refine  --shot SHOT
          Find the existing template inside a new screenshot and re-crop a
          crisp, full-resolution copy around it. This upgrades a blurry
          template once a 1920x1080 desktop capture is available.

  test    --shot SHOT
          Report where the template matches inside a screenshot.
"""

import argparse
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "copybtn_tpl.png")

SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)


def best_match(shot, tpl):
    img = cv2.imread(shot, cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit("cannot read shot: %s" % shot)
    best = None
    for s in SCALES:
        t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        if t.shape[0] > img.shape[0] or t.shape[1] > img.shape[1]:
            continue
        res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, maxl = cv2.minMaxLoc(res)
        if best is None or maxv > best[0]:
            x, y = maxl
            best = (float(maxv), int(x), int(y), t.shape[1], t.shape[0])
    return best


def main():
    ap = argparse.ArgumentParser(description="maintain copybtn_tpl.png")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="crop a box by hand")
    b.add_argument("--shot", required=True)
    b.add_argument("--box", required=True, help="X,Y,W,H")

    r = sub.add_parser("refine", help="re-crop around an existing match")
    r.add_argument("--shot", required=True)

    t = sub.add_parser("test", help="report matches")
    t.add_argument("--shot", required=True)

    args = ap.parse_args()

    if args.cmd == "build":
        x, y, w, h = [int(v) for v in args.box.split(",")]
        img = cv2.imread(args.shot, cv2.IMREAD_COLOR)
        if img is None:
            raise SystemExit("cannot read shot: %s" % args.shot)
        out = img[y:y + h, x:x + w]
        if out.size == 0:
            raise SystemExit("empty crop box")
        cv2.imwrite(TPL, out)
        print("TEMPLATE: %s (%dx%d)" % (TPL, out.shape[1], out.shape[0]))
        return

    if not os.path.exists(TPL):
        raise SystemExit("no template yet: %s" % TPL)
    tpl = cv2.imread(TPL, cv2.IMREAD_COLOR)

    if args.cmd == "test":
        score, x, y, w, h = best_match(args.shot, tpl)
        print("score %.4f at %d,%d size %dx%d (centre %d,%d)"
              % (score, x, y, w, h, x + w // 2, y + h // 2))
        return

    # refine
    score, x, y, w, h = best_match(args.shot, tpl)
    if score < 0.55:
        raise SystemExit("refine aborted: template not found (best score %.4f)" % score)
    img = cv2.imread(args.shot, cv2.IMREAD_COLOR)
    cx, cy = x + w // 2, y + h // 2
    side = max(w, h)
    x0 = max(0, cx - side // 2)
    y0 = max(0, cy - side // 2)
    x1 = min(img.shape[1], x0 + side)
    y1 = min(img.shape[0], y0 + side)
    out = img[y0:y1, x0:x1]
    cv2.imwrite(TPL, out)
    print("REFINED: %s (%dx%d) from match at %d,%d score %.4f"
          % (TPL, out.shape[1], out.shape[0], x, y, score))


if __name__ == "__main__":
    main()
