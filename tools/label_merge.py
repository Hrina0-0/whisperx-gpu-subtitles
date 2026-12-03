#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Merge detector segments with Gemini replies into label-aware subtitle data.

Two things have to be worked out before the SRT can be written.

1.  How many lines does the label badge have?

    Every crop is a vertical stack of two blocks: the badge block (top) and
    the subtitle block (bottom).  Each block is padded by 6 px and the two
    blocks are separated by an 8 px stack gap, so the block boundary always
    shows up as a 20 px gap between the last badge line and the first body
    line.  Lines inside one block keep the original text leading (27 px ...
    60 px), so the *first* gap of about 20 px marks the end of the badge.

2.  Split the Chinese label off the translation.

    Gemini answers with "【鼓组】..." - the bracketed part is the badge
    label in Chinese, the rest translates the subtitle line.  The Japanese
    text of the badge is the first line(s) of Gemini's "还原原文" block.

Outputs
    --out-segments   segments.json + label_cn / label_ja / text
    --out-trans      translations.json whose "rec" no longer carries the
                     【label】 prefix (build_srt.py adds the
                     "label（原文）：译文" prefix itself)

Usage:
    python label_merge.py --segments seg.json --trans trans.json \
        --out-segments seg2.json --out-trans trans2.json --report
"""

import argparse
import json
import os
import re
import sys

import cv2
import numpy as np

# gap between two text lines that separates the badge block from the body
BLOCK_GAP = (18, 22)

# "【鼓组】" at the start of a translation
BRACKET_RE = re.compile(r"^\s*[【\[]([^】\]]{1,24})[】\]]\s*[：:]?\s*")
# "鼓组：xxx" - Gemini's concise variant carries the label as a prefix
PLAIN_RE = re.compile(r"^\s*([^：:，,。！？\s]{1,10})[：:]\s*(\S.*)$")
# "**1. 旋律部分**" - the title line of a chapter card
BOLD_RE = re.compile(r"^\s*\*\*(.+?)\*\*\s*$")
# a label that already carries a qualifier: "副歌和弦（前半）"
QUALIFIED_RE = re.compile(r"^(.+?)（(.+?)）\s*$")


def text_lines(mask, min_ink=2, thresh=90):
    """Row bands that contain ink."""
    h = mask.shape[0]
    on = mask > thresh
    lines = []
    y = 0
    while y < h:
        if on[y].sum() >= min_ink:
            y0 = y
            while y < h and (on[y].sum() >= min_ink
                             or (y + 1 < h and on[y + 1].sum() >= min_ink)):
                y += 1
            lines.append((y0, y - 1))
        else:
            y += 1
    return lines


def badge_line_count(crop_path):
    """How many text lines of the crop belong to the label badge."""
    im = cv2.imread(crop_path, cv2.IMREAD_GRAYSCALE)
    if im is None:
        return 0
    rows = (im > 90).sum(axis=1)
    lines = []
    y = 0
    h = im.shape[0]
    on = rows > 2
    while y < h:
        if on[y]:
            y0 = y
            while y < h and (on[y] or (y + 1 < h and on[y + 1])):
                y += 1
            lines.append((y0, y - 1))
        else:
            y += 1
    for i in range(len(lines) - 1):
        gap = lines[i + 1][0] - lines[i][1] - 1
        if BLOCK_GAP[0] <= gap <= BLOCK_GAP[1]:
            return i + 1
    return 1 if lines else 0


def split_label(text):
    """Split "【鼓组】剩下的译文" into ("鼓组", "剩下的译文")."""
    text = (text or "").strip()
    if not text:
        return "", ""
    m = BRACKET_RE.match(text)
    if m:
        return m.group(1).strip(), text[m.end():].strip()
    return "", text


def split_plain_label(text):
    """Split "鼓组：译文" into ("鼓组", "译文")."""
    text = (text or "").strip()
    if not text:
        return "", ""
    m = PLAIN_RE.match(text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", text


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--trans", required=True)
    ap.add_argument("--out-segments", default="")
    ap.add_argument("--out-trans", default="")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    with open(args.segments, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    segs = raw.get("segments") if isinstance(raw, dict) else raw
    if not isinstance(segs, list):
        raise SystemExit("no segment list in %s" % args.segments)
    with open(args.trans, "r", encoding="utf-8") as fh:
        trans = json.load(fh)

    out_segs = []
    out_trans = {}
    problems = []

    for s in segs:
        name = s.get("name")
        rec = dict(s)
        tr = trans.get(name) or {}
        rec_tr = tr.get("rec") or ""
        conc = tr.get("conc") or ""
        orig_lines = [l.strip() for l in (tr.get("orig_lines") or []) if l.strip()]

        crop = s.get("crop")
        nbadge = badge_line_count(crop) if crop and os.path.exists(crop) else 0

        rec_raw = tr.get("rec") or ""
        rec_lines = [l.strip() for l in rec_raw.splitlines() if l.strip()]
        label_cn, body = "", ""
        if rec_lines:
            bold = BOLD_RE.match(rec_lines[0])
            if bold and len(rec_lines) > 1:
                # chapter card: a bold title plus the list of chapters
                label_cn = bold.group(1).strip()
                body = " / ".join(rec_lines[1:])
            else:
                label_cn, body = split_label(rec_raw)
                body = " / ".join(l.strip() for l in body.splitlines() if l.strip())
        if not label_cn and not body:
            label_cn, body = split_plain_label(conc)
        if not body:
            body = " / ".join(l.strip() for l in (tr.get("orig") or "").splitlines()
                              if l.strip())

        label_ja = ""
        if nbadge and orig_lines:
            badge_text = orig_lines[0]
            if "[" in badge_text or "［" in badge_text:
                # the badge was cut off by the screen edge ("1.メ［ロ］") -
                # such a fragment must not be used as a label
                badge_text = ""
            label_ja = badge_text
            if nbadge > 1 and not re.search(r"[Ee] 大调|Key|调性", body):
                # the second badge line carries the key ("Key=E"), which has
                # to show up somewhere in the Chinese text
                problems.append("%s: 2-line badge, the key is not in the text" % name)
        if nbadge and not orig_lines:
            problems.append("%s: no 还原原文, badge text unknown" % name)
        if not nbadge:
            problems.append("%s: no badge detected in the crop" % name)

        qual = QUALIFIED_RE.match(label_cn)
        if qual and label_ja:
            # the Chinese label already owns a bracket ("副歌和弦（前半）") -
            # the Japanese badge joins it instead of opening a second one
            label_cn = "%s（%s / %s）" % (qual.group(1), qual.group(2), label_ja)
            label_ja = ""

        rec["label_cn"] = label_cn
        rec["label_ja"] = label_ja
        rec["text"] = body
        out_segs.append(rec)

        out_tr = dict(tr)
        out_tr["rec"] = body
        out_tr["label_cn"] = label_cn
        out_tr["label_ja"] = label_ja
        out_trans[name] = out_tr

        if args.report:
            cue = ""
            if label_cn and label_ja and label_cn != label_ja:
                cue = "%s（%s）：%s" % (label_cn, label_ja, body)
            elif label_cn:
                cue = "%s：%s" % (label_cn, body)
            else:
                cue = body
            print("%-8s %6.2f-%6.2f badge=%d %s" % (name, s["start"], s["end"],
                                                     nbadge, cue))

    if args.out_segments:
        payload = raw if isinstance(raw, dict) else {"segments": out_segs}
        if isinstance(payload, dict):
            payload = dict(payload)
            payload["segments"] = out_segs
        with open(args.out_segments, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print("wrote %s" % args.out_segments)

    if args.out_trans:
        with open(args.out_trans, "w", encoding="utf-8") as fh:
            json.dump(out_trans, fh, ensure_ascii=False, indent=1)
        print("wrote %s" % args.out_trans)

    print("segments=%d translated=%d problems=%d" %
          (len(out_segs), sum(1 for s in out_segs if out_trans.get(s["name"], {}).get("rec")),
           len(problems)))
    for p in problems:
        print("  ! %s" % p)


if __name__ == "__main__":
    main()
