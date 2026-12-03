#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""体检补充：字幕的「文字顺序」必须和 ASR 原文一致。

查什么：
  把 ASR 原文（按识别顺序）和字幕文字（按时间顺序）各自串成一条长串，
  再做一次 diff。如果 diff 里有大段的「这边有、那边没有」，
  说明**文字被挂到了错误的时间点上** —— 字幕看着有内容，字数也对得上，
  但每句话出现在错误的位置，读者会看到"驴唇不对马嘴"的字幕。

  这一项能查出来的问题（2026-11-04 实际踩到）：
    识别块归属用「段序号 -> 块」的平行表维护，而幻觉过滤会丢弃段、
    改变段的下标，平行表没跟着重排 —— 从被丢弃的那段起，
    后面所有段的识别块都错位一位，对齐窗口被钳成 0.2 秒碎片，
    596 个字（12.5%）失配，最后被吸回边界，文字和时码彻底错位。

用法：
    .\\.venv\\Scripts\\python.exe test\\check_order.py <输出目录>
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})")
WS = re.compile(r"\s+")


def read_srt(path: Path):
    cues = []
    # SRT 可能是 CRLF 行尾，统一成 LF 再切块
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    for block in raw.strip().split("\n\n"):
        lines = [x for x in block.splitlines() if x.strip()]
        if len(lines) < 2:
            continue
        m = TS.search(lines[1])
        if not m:
            continue
        cues.append(" ".join(lines[2:]).strip())
    return cues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--srt", default=None, help="字幕文件路径（默认取 <dir>/subtitle.srt）")
    ap.add_argument("--max-diff", type=int, default=40, help="单处差异超过多少字算异常")
    args = ap.parse_args()

    d = Path(args.dir)
    blob = json.loads((d / "asr.json").read_text(encoding="utf-8"))
    segs = blob.get("segments") or []
    srt_path = Path(args.srt) if args.srt else (d / "subtitle.srt")
    cues = read_srt(srt_path)

    norm = lambda s: WS.sub("", s)
    asr_all = "".join(norm(s["text"]) for s in segs)
    sub_all = "".join(norm(c) for c in cues)

    print(f"[o] ASR {len(asr_all)} 字 / 字幕 {len(sub_all)} 字")

    # 1) 顺序一致性
    sm = difflib.SequenceMatcher(None, asr_all, sub_all, autojunk=False)
    bad = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        span = max(i2 - i1, j2 - j1)
        if span >= args.max_diff:
            bad.append((tag, asr_all[i1:i2], sub_all[j1:j2], span))

    if not bad:
        print("[o] 文字顺序一致 ✓")
    else:
        print(f"[o] ✗ 文字顺序有 {len(bad)} 处大段错位：")
        for tag, a, b, span in bad[:8]:
            print(f"    [{tag}] {span} 字")
            print(f"       ASR : {a[:60]}")
            print(f"       字幕 : {b[:60]}")

    # 2) 识别块归属自检：段的词级时间戳应当落在它自己声明的识别块里
    clips = blob.get("clips") or []
    outside = []
    for i, s in enumerate(segs):
        ci = s.get("clip")
        if ci is None or not (0 <= ci < len(clips)):
            continue
        c0 = float(clips[ci]["start"])
        c1 = float(clips[ci]["end"])
        ws = [float(w["start"]) for w in (s.get("words") or []) if w.get("start") is not None]
        we = [float(w["end"]) for w in (s.get("words") or []) if w.get("end") is not None]
        if not ws:
            continue
        if min(ws) < c0 - 1e-6 or max(we) > c1 + 1e-6:
            outside.append((i, ci, c0, c1, min(ws), max(we), s["text"]))

    if not outside:
        print("[o] 每段的词级时间戳都在自己的识别块内 ✓")
    else:
        print(f"[o] ✗ {len(outside)} 段的词级时间戳越出了自己的识别块：")
        for i, ci, c0, c1, a, b, txt in outside[:8]:
            print(f"    段{i} 块{ci}={c0:.2f}-{c1:.2f} 词级={a:.2f}-{b:.2f} {txt[:26]}")

    return 1 if (bad or outside) else 0


if __name__ == "__main__":
    sys.exit(main())
