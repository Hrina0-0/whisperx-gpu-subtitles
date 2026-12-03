#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""诊断日语字幕「标点后字符乱序」：检查 ASR 缓存里词级时间戳的顺序。

用法：python diag_order.py <asr.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    blob = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    segs = blob.get("segments") or []
    print(f"segments: {len(segs)}")
    total_bad = 0
    for si, seg in enumerate(segs):
        words = seg.get("words") or []
        if not words:
            continue
        # 1) 词序 vs 段文本
        wtext = "".join((w.get("word") or "") for w in words)
        stext = (seg.get("text") or "").strip()
        # 2) 时间是否单调
        starts = [float(w.get("start") or 0.0) for w in words]
        ends = [float(w.get("end") or 0.0) for w in words]
        nonmono = [
            i for i in range(1, len(words))
            if starts[i] < starts[i - 1] - 1e-6 or ends[i] < ends[i - 1] - 1e-6
        ]
        if wtext != stext:
            total_bad += 1
            print(f"\n=== 段 {si} 词序与段文本不一致 ===")
            print(f"  段文本: {stext[:80]}")
            print(f"  词拼接: {wtext[:80]}")
            if nonmono:
                print(f"  时间非单调位置(前10): {nonmono[:10]}")
                for i in nonmono[:6]:
                    lo = max(0, i - 3)
                    print("    ", [
                        (words[j].get("word"), round(starts[j], 3), round(ends[j], 3))
                        for j in range(lo, min(len(words), i + 4))
                    ])
    print(f"\n不一致的段: {total_bad}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
