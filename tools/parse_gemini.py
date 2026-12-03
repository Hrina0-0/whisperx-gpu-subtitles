#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Parse Gemini replies into a per-image translation table.

Gemini answers once per screenshot. Depending on the batch and on the model
it answers either as plain text

    ### cap_001
    原文: とても簡単にリアルに歌ってくれるのおすすめです
    推荐翻译: 操作非常简单就能唱得十分逼真，非常推荐大家使用。
    精炼版: 唱得极为逼真且操作简便，很推荐。

or as markdown, where the original text and the recommended translation can
span several lines

    ### w4_002

    **还原原文：**
    メロ作りのアイデア
    メロディをキャッチーにするために［〇〇を］もってきます

    * **推荐翻译：** 【旋律创作思路】为了让旋律听起来更加朗朗上口（抓耳）……
    * **精炼版：** 旋律思路：为了让旋律更抓耳，这里引入了［该音型］。

Both are handled here. Several labels are accepted for the original text
("原文", "还原原文", "画面文字") and the two translation fields are
"推荐翻译" (preferred) and "精炼版" (concise).

A heading names one or more images: "### cap_001" or "### w2_141 / w2_142".

Usage:
    python parse_gemini.py batch_000.txt batch_001.txt ... -o translations.json
    python parse_gemini.py gbatch/*.txt --report
"""

import argparse
import glob
import json
import os
import re
import sys

# A heading names one or more images.
HEAD_RE = re.compile(r"^#{2,4}\s*(.+?)\s*$", re.M)
NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*_\d+")

LABELS = {
    "rec": ("推荐翻译", "推荐译法", "翻译", "译文"),
    "conc": ("精炼版", "精简版", "简洁版", "简洁翻译"),
    "orig": ("还原原文", "原文", "画面文字", "原文字幕"),
}
_ALIAS2KEY = {}
for _k, _v in LABELS.items():
    for _a in _v:
        _ALIAS2KEY[_a] = _k

# "### 名称" style field markers, with or without a leading bullet
FIELD_RE = re.compile(
    r"^\s*[\*\-]?\s*\**\s*(" + "|".join(
        re.escape(a) for v in LABELS.values() for a in v
    ) + r")\s*\**\s*[:：]\s*(.*)$")

# "*(注：...)" remarks that Gemini appends below a block
NOTE_RE = re.compile(r"^\s*[\*\-]?\s*[（(]?\s*注[：:]")
# horizontal rules between blocks
SEP_RE = re.compile(r"^\s*(---+|===+|\*\*\*+|___+)\s*$")


def _strip_markup(val):
    val = val.strip()
    val = re.sub(r"^\*+|\*+$", "", val).strip()
    return val


def _split_fields(block):
    """Split one heading block into {key: [lines]}."""
    out = {"rec": [], "conc": [], "orig": []}
    cur = None
    for raw in block.splitlines():
        line = raw.strip()
        if not line or SEP_RE.match(line) or NOTE_RE.match(line):
            continue
        m = FIELD_RE.match(line)
        if m:
            cur = _ALIAS2KEY.get(m.group(1))
            val = _strip_markup(m.group(2))
            if cur and val:
                out[cur].append(val)
            continue
        if cur:
            out[cur].append(line)
    return out


def parse(text):
    """Return {name: {rec, conc, orig, orig_lines}} for one reply blob."""
    heads = list(HEAD_RE.finditer(text))
    out = {}
    if not heads:
        return out
    for i, h in enumerate(heads):
        block = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        names = NAME_RE.findall(h.group(1))
        if not names:
            continue
        fields = _split_fields(block)
        rec = "\n".join(fields["rec"]).strip()
        conc = "\n".join(fields["conc"]).strip()
        orig = "\n".join(fields["orig"]).strip()
        orig_lines = [l for l in fields["orig"] if l.strip()]
        if not rec and not conc:
            continue
        for n in names:
            out[n] = {
                "rec": rec,
                "conc": conc,
                "orig": orig,
                "orig_lines": orig_lines,
            }
    return out


def main():
    ap = argparse.ArgumentParser(description="parse Gemini replies into a translation table")
    ap.add_argument("files", nargs="+", help="reply text files (or globs)")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--report", action="store_true", help="print a per-name summary")
    args = ap.parse_args()

    paths = []
    for f in args.files:
        expanded = glob.glob(f)
        paths.extend(expanded if expanded else [f])

    table = {}
    empty_files = []
    for p in sorted(paths):
        if not os.path.exists(p):
            print("missing: %s" % p, file=sys.stderr)
            continue
        # utf-8-sig also drops the BOM, which would otherwise hide the first
        # heading from HEAD_RE
        with open(p, "r", encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
        got = parse(text)
        if not got:
            empty_files.append(p)
        for k, v in got.items():
            table[k] = v

    print("files=%d parsed=%d unique=%d" % (len(paths), len(table), len(table)))
    if empty_files:
        print("WARNING: no named section found in %d file(s):" % len(empty_files))
        for p in empty_files[:10]:
            print("   %s" % os.path.basename(p))

    if args.report:
        for k in sorted(table):
            v = table[k]
            print("%s | rec=%s | conc=%s" % (k, (v["rec"] or "-").replace("\n", " ")[:48],
                                            (v["conc"] or "-").replace("\n", " ")[:32]))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(table, fh, ensure_ascii=False, indent=1)
        print("wrote %s" % args.out)


if __name__ == "__main__":
    main()
