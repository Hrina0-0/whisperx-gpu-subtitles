#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""分析 align_debug_*.json：排序倒序到底是怎么产生的。

用法：python analyze_inversions.py <align_debug.json>
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "asr"))
from subtitle_writer import PUNCT_CHARS as PUNCT  # noqa: E402


def main() -> int:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    words = data["words"]
    inv = data["inversions"]
    print(f"总词 {len(words)} / 倒序 {len(inv)} 处")

    same_win = 0
    cross_win = 0
    kinds = Counter()
    for v in inv:
        w = v["word"] or ""
        kinds["标点" if all(c in PUNCT for c in w) else "其它"] += 1

    # 逐个看倒序词与它的前一个词（按文本顺序还原）
    by_ord = {w["_ord"]: w for w in words}
    print(f"倒序词类型: {dict(kinds)}")
    print()
    for v in inv[:12]:
        o = v["ord"]
        prev_txt = by_ord.get(o - 1, {})
        nxt_txt = by_ord.get(o + 1, {})
        # 文本顺序里，这个字前面是什么、后面是什么
        print(
            f"  ord={o} win={v.get('win')} seg={v.get('seg')} "
            f"字={v['word']!r} start={v['start']:.3f} end={v['end']:.3f}"
        )
        print(
            f"      文本序前一个={prev_txt.get('word')!r}@{prev_txt.get('start')}"
            f"  后一个={nxt_txt.get('word')!r}@{nxt_txt.get('start')}"
        )
        # 同窗口还是跨窗口
        if prev_txt.get("_win") == v.get("win"):
            same_win += 1
        else:
            cross_win += 1
    print(f"\n同窗口内倒序 {same_win} / 跨窗口倒序 {cross_win}")

    # 统计每个窗口内部是否单调
    bad_windows = []
    for wi in sorted({w["_win"] for w in words}):
        ws = [w for w in words if w["_win"] == wi]
        starts = [w["start"] for w in ws]
        if any(starts[i] < starts[i - 1] - 1e-6 for i in range(1, len(starts))):
            bad_windows.append(wi)
    print(f"窗口内时间非单调的窗口: {bad_windows}")

    # 全局：排序后时间序列是否单调
    starts = [w["start"] for w in words]
    nm = [i for i in range(1, len(starts)) if starts[i] < starts[i - 1] - 1e-6]
    print(f"排序后全局时间非单调点: {len(nm)} 处，前 10: {nm[:10]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
