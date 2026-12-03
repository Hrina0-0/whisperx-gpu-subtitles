#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""新旧字幕对比：文字是否一致、时间轴差了多少。

用法：
    .\\.venv\\Scripts\\python.exe test\\compare_srt.py 旧.srt 新.srt
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})")


def read_srt(path: Path):
    cues = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = [x for x in block.strip().split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = TS.search(lines[1])
        if not m:
            continue

        def t(i):
            h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
            return h * 3600 + mi * 60 + s + ms / 1000

        cues.append((t(1), t(5), " ".join(lines[2:])))
    return cues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("new")
    args = ap.parse_args()

    old = read_srt(Path(args.old))
    new = read_srt(Path(args.new))
    print(f"[cmp] 旧 {len(old)} 条，新 {len(new)} 条")

    a = "".join(c[2] for c in old)
    b = "".join(c[2] for c in new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    same = sum(o[2] - o[1] for o in sm.get_opcodes() if o[0] == "equal")
    print(f"[cmp] 文字相似度 {same / max(1, len(b)) * 100:.2f}%  （旧 {len(a)} 字 / 新 {len(b)} 字）")

    # 逐条按字符位置配对，比较时间
    old_pos, new_pos = [], []
    for c in old:
        for _ in c[2]:
            old_pos.append((c[0], c[1]))
    for c in new:
        for _ in c[2]:
            new_pos.append((c[0], c[1]))
    deltas = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            continue
        for k in range(i2 - i1):
            if i1 + k >= len(old_pos) or j1 + k >= len(new_pos):
                continue
            deltas.append(new_pos[j1 + k][0] - old_pos[i1 + k][0])

    if deltas:
        deltas_sorted = sorted(deltas)
        n = len(deltas)
        print(
            f"[cmp] 同一位置的字幕起点差：均值 {sum(deltas) / n:+.3f}s  "
            f"中位 {deltas_sorted[n // 2]:+.3f}s  "
            f"最大 {deltas_sorted[-1]:+.3f}s  最小 {deltas_sorted[0]:+.3f}s"
        )
        print(
            f"[cmp] 差 > 0.3s 的字数 {sum(1 for d in deltas if abs(d) > 0.3)}/{n}  "
            f"({sum(1 for d in deltas if abs(d) > 0.3) / n * 100:.1f}%)"
        )
        worst = sorted(range(n), key=lambda i: -abs(deltas[i]))[:8]
        for i in worst:
            print(f"       Δ{deltas[i]:+7.3f}s  旧 {old_pos[i][0]:8.2f} → 新 {new_pos[i][0]:8.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
