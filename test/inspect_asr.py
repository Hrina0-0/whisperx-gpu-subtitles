#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""看看 ASR 结果里哪些段可疑：置信度最低的、最长的。

用法：
    .\\.venv\\Scripts\\python.exe test\\inspect_asr.py <asr.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main() -> int:
    path = Path(sys.argv[1])
    blob = json.loads(path.read_text(encoding="utf-8"))
    segs = blob["segments"]

    def lp(s):
        v = s.get("avg_logprob")
        return 9.0 if v is None else float(v)

    print(f"[i] 段数 {len(segs)}  语音区间 {len(blob.get('speech_intervals') or [])}")
    print("\n--- 置信度最低的 6 段 ---")
    for s in sorted(segs, key=lp)[:6]:
        dur = s["end"] - s["start"]
        nw = len(s.get("words") or [])
        print(
            f"  lp={lp(s):6.2f} {s['start']:8.2f}-{s['end']:8.2f} ({dur:6.2f}s)"
            f" {nw:4d}词  {s['text'][:42]}"
        )
    print("\n--- 最长的 6 段（按时长）---")
    for s in sorted(segs, key=lambda s: s["end"] - s["start"], reverse=True)[:6]:
        dur = s["end"] - s["start"]
        nw = len(s.get("words") or [])
        print(
            f"  lp={lp(s):6.2f} {s['start']:8.2f}-{s['end']:8.2f} ({dur:6.2f}s)"
            f" {nw:4d}词  {s['text'][:42]}"
        )
    print("\n--- 逐段时长分布 ---")
    ds = sorted(s["end"] - s["start"] for s in segs)
    print(f"  中位 {ds[len(ds) // 2]:.2f}s  最长 {ds[-1]:.2f}s  合计 {sum(ds):.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
