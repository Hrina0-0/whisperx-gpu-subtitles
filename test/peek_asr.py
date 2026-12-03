#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""查看 ASR 缓存里的分段 / 词级时间 / VAD 语音区间。

用法：python peek_asr.py <asr.json> [起秒] [止秒]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

blob = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
lo = float(sys.argv[2]) if len(sys.argv) > 2 else -1e9
hi = float(sys.argv[3]) if len(sys.argv) > 3 else 1e9

print("keys:", list(blob.keys()))
segs = blob["segments"]
print("segments:", len(segs))
if segs:
    print("seg keys:", list(segs[0].keys()))

print(f"--- segments overlapping {lo}-{hi} ---")
for s in segs:
    if s.get("end", 0) >= lo and s.get("start", 1e9) <= hi:
        print(f"[{s.get('start', 0):.2f}-{s.get('end', 0):.2f}] {s.get('text')!r}")
        for w in s.get("words") or []:
            print(f"    {w.get('start', 0):.2f}-{w.get('end', 0):.2f} {w.get('word')!r}")

print(f"--- speech intervals overlapping {lo}-{hi} ---")
for a, c in blob.get("speech_intervals", []):
    if c >= lo and a <= hi:
        print(f"  {a:.2f}-{c:.2f} (len {c - a:.2f})")
