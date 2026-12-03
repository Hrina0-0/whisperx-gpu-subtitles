#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Structural checks for a generated SRT.

Checks:
  * block numbering is 1..N with no gaps
  * every timestamp parses and start < end
  * cues are ordered and never overlap
  * no empty subtitle text
  * brackets are balanced in every cue
  * reports coverage and lists cues that still contain kana

Exit code is 0 when the file passes, 1 otherwise.

Usage:
    python validate_srt.py out.srt [--duration 83.24]
"""

import argparse
import re
import sys

TS = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")
KANA = re.compile(r"[\u3040-\u30ff]")
PAIRS = (("（", "）"), ("(", ")"), ("【", "】"), ("[", "]"), ("《", "》"), ("「", "」"))


def parse_ts(s):
    m = TS.match(s.strip())
    if not m:
        return None
    g = [int(x) for x in m.groups()]
    return g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0


def parse_range(line):
    """Parse 'HH:MM:SS,mmm --> HH:MM:SS,mmm' into (start, end) seconds."""
    parts = line.split("-->")
    if len(parts) != 2:
        return None
    a = parse_ts(parts[0])
    b = parse_ts(parts[1])
    if a is None or b is None:
        return None
    return a, b


def parse_srt(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        raw = fh.read()
    blocks = [b for b in re.split(r"\r?\n\r?\n", raw.strip()) if b.strip()]
    cues = []
    for b in blocks:
        lines = [l for l in b.splitlines() if l.strip() != ""]
        if len(lines) < 2:
            continue
        idx = lines[0].strip()
        times = lines[1]
        text = "\n".join(lines[2:])
        cues.append({"index": idx, "times": times, "text": text})
    return cues


def main():
    ap = argparse.ArgumentParser(description="validate an SRT file")
    ap.add_argument("srt")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="media duration in seconds, for a coverage percentage")
    ap.add_argument("--show-kana", type=int, default=10, help="how many kana-bearing cues to print")
    args = ap.parse_args()

    cues = parse_srt(args.srt)
    errors = []
    warnings = []

    if not cues:
        print("FAIL: no cues parsed from %s" % args.srt)
        return 1

    prev_end = -1.0
    for i, c in enumerate(cues, 1):
        if c["index"] != str(i):
            errors.append("cue %d: index is '%s'" % (i, c["index"]))
        t = parse_range(c["times"])
        if t is None:
            errors.append("cue %d: bad timestamp '%s'" % (i, c["times"]))
            continue
        a, b = t
        if b <= a:
            errors.append("cue %d: end <= start (%s)" % (i, c["times"]))
        if a < prev_end - 1e-3:
            errors.append("cue %d: overlaps previous (start %.3f < %.3f)" % (i, a, prev_end))
        prev_end = max(prev_end, b)
        if not c["text"].strip():
            errors.append("cue %d: empty text" % i)
        for op, cl in PAIRS:
            if c["text"].count(op) != c["text"].count(cl):
                errors.append("cue %d: unbalanced %s%s" % (i, op, cl))

    first = parse_range(cues[0]["times"])
    span = (prev_end - first[0]) if first else 0.0
    covered = 0.0
    for c in cues:
        r = parse_range(c["times"])
        if r:
            covered += r[1] - r[0]

    kana = [(i, c["text"]) for i, c in enumerate(cues, 1) if KANA.search(c["text"])]

    print("cues=%d  span=%.2fs  covered=%.2fs" % (len(cues), span, covered))
    if args.duration:
        print("coverage: %.1f%% of %.2fs" % (100.0 * covered / args.duration, args.duration))
    if kana:
        warnings.append("%d cue(s) still contain kana" % len(kana))
        for i, t in kana[: args.show_kana]:
            print("   kana  #%-4d %s" % (i, t.replace("\n", " / ")[:70]))

    if errors:
        print("\nFAIL: %d error(s)" % len(errors))
        for e in errors[:40]:
            print("   " + e)
        return 1
    print("\nPASS: structure OK" + ("" if not warnings else "  (warnings: %s)" % "; ".join(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
