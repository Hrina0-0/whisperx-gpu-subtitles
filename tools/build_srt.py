#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Build the Chinese subtitle SRT from detected segments + Gemini translations.

Two inputs:

  segments.json   detector output, a list of
                   {"name", "start", "end", "label", "label_ja", "label_cn"}
                   `label*` is optional: it is the standalone word that sits
                   above/beside the subtitle line (e.g. "Chord", "Drum").

  translations.json
                   {"cap_001": {"rec": "...", "conc": "...", "orig": "..."}}
                   as produced by parse_gemini.py

Text composition, matching the house style of the delivered SRTs:

  * screen shows a label AND a sentence
        鼓组（Drums）：军鼓部分按 2-Step 的律动感觉来排布。
  * screen shows only a sentence
        操作非常简单就能唱得十分逼真，非常推荐大家使用。

  "推荐翻译" wins; "精炼版" is the fallback when it is missing.

Post-processing:
  * neighbouring entries whose text is nearly identical (difflib >= 0.90)
    and that are close in time (<= 1.2 s apart) collapse into one - this
    removes the fragments a moving bar chart carves a single line into.
  * every entry but the last ends 0.1 s before the next one starts, so the
    cues never overlap and the gap reads as a deliberate beat.

Usage:
    python build_srt.py --segments seg.json --trans trans.json -o out.srt
"""

import argparse
import difflib
import json
import os
import re
import sys

EPS = 0.001

# A speaker tag Gemini adds when it can tell the outline colour apart, e.g.
# "【紫】伦德瓦伊的中心轴".  The delivered SRTs are single-stream, so it goes.
LABEL_RE = re.compile(r"[\u3010][^\u3011]{1,8}[\u3011]")

# Editorial notes Gemini puts in brackets when a crop was clipped or when a
# line continues the previous one.  They are not part of what was said.
EDITORIAL = ("\u540c\u4e0a\u5e27", "\u540c\u4e0a\u53e5", "\u540c\u4e0a",
             "\u63a5\u4e0a\u53e5", "\u63a5\u4e0a\u6587", "\u540c\u4e0a\u6587")
PAREN_RE = re.compile(r"[\uff08(]([^\uff08()\uff09)]{0,24})[\uff09)]")
BREAK_AFTER = "\uff0c\u3001\uff1b\uff1a\u3002\uff01\uff1f\uff09\u300d\u300f\u201d\u2019"


def _paren_clean(m):
    inner = m.group(1)
    if any(k in inner for k in EDITORIAL):
        return ""
    return m.group(0)


# Chinese line-break rules: a closing bracket or a terminal punctuation mark
# may not start a line, and an opening bracket may not end one.
NO_START = "）］｝」』》〉”’、。，！？：；…—～%)]},.;:!?"
NO_END = "（［｛「『《〈“‘([{"

# Chinese line-break rules: a closing bracket or a terminal punctuation mark
# may not start a line, and an opening bracket may not end one.
NO_START = "）］｝」』》〉”’、。，！？：；…—～%)]},.;:!?"
NO_END = "（［｛「『《〈“‘([{"


# Chinese line-break rules: a closing bracket or a terminal punctuation mark
# may not start a line, and an opening bracket may not end one.
NO_START = "）］｝」』》〉”’、。，！？：；…—～%)]},.;:!?"
NO_END = "（［｛「『《〈“‘([{"


def clean_text(text):
    """Drop the speaker tag and the editorial brackets."""
    if not text:
        return ""
    t = LABEL_RE.sub("", text)
    t = PAREN_RE.sub(_paren_clean, t)
    t = re.sub(r"[\s\u3000]+", " ", t)
    return t.strip()


def wrap_text(line, width):
    """Wrap one CJK line at `width`, preferring a break after punctuation."""
    if width <= 0 or len(line) <= width:
        return line
    out = []
    i = 0
    n = len(line)
    while i < n:
        if n - i <= width:
            out.append(line[i:])
            break
        window = line[i:i + width]
        p = -1
        for j in range(len(window) - 1, 0, -1):
            if window[j] in BREAK_AFTER and j >= width * 0.5:
                p = j
                break
        cut = p + 1 if p >= 0 else width
        # an opening bracket may not end the line
        while cut > 1 and line[i + cut - 1] in NO_END:
            cut -= 1
        # a quoted span stays in one piece unless it is too long to fit
        seg = line[i:i + cut]
        if (seg.count("\u201c") + seg.count("\u2018")
                > seg.count("\u201d") + seg.count("\u2019")):
            closes = [c for c in (line.find("\u201d", i + cut),
                                   line.find("\u2019", i + cut)) if c != -1]
            if closes:
                end = min(closes) - i + 1
                if end <= width + 4:
                    cut = end
        # a closing bracket or a terminal punctuation mark may not start the
        # next line, so it hangs on the end of the current one
        while i + cut < n and line[i + cut] in NO_START and cut <= width + 4:
            cut += 1
        out.append(line[i:i + cut])
        i += cut
    return "\n".join(out)


def fmt_ts(t):
    if t < 0:
        t = 0.0
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def compose(seg, tr, field="auto", do_clean=False):
    """Label prefix + translation, or just the translation."""
    label_cn = (seg.get("label_cn") or "").strip()
    label_ja = (seg.get("label_ja") or seg.get("label") or "").strip()
    label = (seg.get("label") or "").strip()

    prefix = ""
    if label_cn or label_ja:
        if label_cn and label_ja and label_cn != label_ja:
            prefix = "%s（%s）" % (label_cn, label_ja)
        elif label_cn:
            prefix = label_cn
        else:
            prefix = label_ja
    elif label:
        prefix = label

    body = ""
    if tr:
        if field == "rec":
            body = (tr.get("rec") or "").strip() or (tr.get("conc") or "").strip()
        elif field == "conc":
            body = (tr.get("conc") or "").strip() or (tr.get("rec") or "").strip()
        else:
            body = (tr.get("rec") or "").strip() or (tr.get("conc") or "").strip()
    if not body:
        body = (seg.get("text") or "").strip()
    if do_clean:
        body = clean_text(body)

    if prefix and body:
        return "%s：%s" % (prefix, body)
    return prefix or body


def merge(entries, threshold, gap):
    """Collapse near-duplicate neighbours."""
    out = []
    for e in entries:
        if not e["text"]:
            continue
        if out:
            prev = out[-1]
            same = difflib.SequenceMatcher(None, prev["text"], e["text"]).ratio()
            if same >= threshold and (e["start"] - prev["end"]) <= gap:
                prev["end"] = max(prev["end"], e["end"])
                continue
        out.append(dict(e))
    return out


def merge_overlaps(entries, sep="\n"):
    """Fold cues that are on screen at the same time into a single cue.

    A subtitle player shows one box at a time, so two overlapping cues mean
    one of them is never read.  The video puts a narration line at the top of
    the frame and the characters' lines at the bottom, and both are spoken, so
    they are kept as the separate lines of one cue, ordered the way they are
    stacked in the frame.
    """
    groups = []
    for e in entries:
        if groups and e["start"] < groups[-1]["end"] - EPS:
            g = groups[-1]
            g["end"] = max(g["end"], e["end"])
            g["parts"].append(e)
        else:
            g = dict(e)
            g["parts"] = [e]
            groups.append(g)
    for g in groups:
        if len(g["parts"]) > 1:
            parts = sorted(g["parts"], key=lambda p: (p["box"][1], p["box"][0]))
            texts = []
            for p in parts:
                t = p["text"]
                if t and t not in texts:
                    texts.append(t)
            g["text"] = sep.join(texts)
    return groups


def main():
    ap = argparse.ArgumentParser(description="build a Chinese SRT")
    ap.add_argument("--segments", required=True)
    ap.add_argument("--trans", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--merge-threshold", type=float, default=0.90)
    ap.add_argument("--merge-gap", type=float, default=1.2)
    ap.add_argument("--merge-overlaps", action="store_true",
                    help="join cues that overlap in time into one cue, one line each")
    ap.add_argument("--field", choices=("auto", "rec", "conc"), default="auto",
                    help="translation field to use: rec=推荐翻译, conc=精炼版")
    ap.add_argument("--clean", action="store_true",
                    help="drop the speaker tag and the editorial brackets")
    ap.add_argument("--wrap", type=int, default=0,
                    help="wrap every line at this many characters (0 = off)")
    ap.add_argument("--trim", type=float, default=0.1,
                    help="seconds to cut off the tail of each cue before the next one starts")
    ap.add_argument("--no-bom", action="store_true", help="write UTF-8 without BOM")
    args = ap.parse_args()

    with open(args.segments, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    # the detectors write {"segments": [...]}, older runs wrote a bare list
    segs = raw.get("segments") if isinstance(raw, dict) else raw
    if not isinstance(segs, list):
        raise SystemExit("no segment list in %s" % args.segments)
    with open(args.trans, "r", encoding="utf-8") as fh:
        trans = json.load(fh)

    entries = []
    missing = []
    for s in segs:
        tr = trans.get(s.get("name"))
        if tr is None:
            missing.append(s.get("name"))
            tr = {}
        text = compose(s, tr, args.field, args.clean)
        if not text:
            continue
        box = s.get("box") or [0, 0, 0, 0]
        entries.append({"start": float(s["start"]), "end": float(s["end"]),
                        "text": text, "box": list(box)})

    entries.sort(key=lambda e: (e["start"], e["end"]))
    entries = merge(entries, args.merge_threshold, args.merge_gap)
    if args.merge_overlaps:
        entries = merge_overlaps(entries)
    if args.wrap > 0:
        for e in entries:
            e["text"] = "\n".join(wrap_text(line, args.wrap)
                                  for line in e["text"].split("\n"))

    for i in range(len(entries) - 1):
        limit = entries[i + 1]["start"] - args.trim
        if entries[i]["end"] > limit:
            entries[i]["end"] = max(entries[i]["start"] + EPS, limit)

    lines = []
    for i, e in enumerate(entries, 1):
        lines.append(str(i))
        lines.append("%s --> %s" % (fmt_ts(e["start"]), fmt_ts(e["end"])))
        lines.append(e["text"])
        lines.append("")

    enc = "utf-8" if args.no_bom else "utf-8-sig"
    with open(args.out, "w", encoding=enc, newline="\n") as fh:
        fh.write("\n".join(lines))

    span = (entries[-1]["end"] - entries[0]["start"]) if entries else 0.0
    covered = sum(e["end"] - e["start"] for e in entries)
    print("entries=%d  missing_translation=%d  span=%.2fs  covered=%.2fs" %
          (len(entries), len(missing), span, covered))
    if missing:
        print("no translation for: %s%s" %
              (", ".join(str(m) for m in missing[:20]), " ..." if len(missing) > 20 else ""))
    print("wrote %s (%d bytes)" % (args.out, os.path.getsize(args.out)))


if __name__ == "__main__":
    main()
