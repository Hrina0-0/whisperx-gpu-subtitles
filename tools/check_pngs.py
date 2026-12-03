#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Verify that every given file is a real, decodable PNG.

The Gemini composer silently accepts a file it cannot read: the chip turns
red, shows a garbled name and the send button stays grey.  A truncated or
mislabelled PNG is the usual cause, so every image is checked *before* it is
put on the clipboard.

Usage:
    python check_pngs.py a.png b.png ...

Output (one line per file) and a non-zero exit code if anything is broken.
"""

import sys

import cv2
import numpy as np


def check(path):
    im = cv2.imread(path, cv2.IMREAD_COLOR)
    if im is None:
        return "BROKEN cannot decode"
    if im.size == 0:
        return "BROKEN empty"
    h, w = im.shape[:2]
    if w < 16 or h < 16:
        return "BROKEN too small %dx%d" % (w, h)
    if im.dtype != np.uint8:
        return "BROKEN dtype %s" % im.dtype
    if im.ndim != 3 or im.shape[2] != 3:
        return "BROKEN shape %s" % (im.shape,)
    return "OK %dx%d" % (w, h)


def main():
    if len(sys.argv) < 2:
        print("usage: check_pngs.py <file> [...]")
        return 2
    bad = 0
    for path in sys.argv[1:]:
        try:
            res = check(path)
        except Exception as exc:                       # noqa: BLE001
            res = "BROKEN %s" % exc
        flag = "OK" if res.startswith("OK") else "BROKEN"
        if flag != "OK":
            bad += 1
        print("%s %s %s" % (flag, path, res))
    print("checked %d file(s), %d broken" % (len(sys.argv) - 1, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
