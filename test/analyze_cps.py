#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""字幕阅读速度分布分析：区分「整体太快」和「个别超短 cue 拉高极值」。

同时列出真正需要关注的极端 cue（短时长 + 高字数），这些才是观众看不清的。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def sec(t: str) -> float:
    h, mi, s, ms = TS.match(t.strip()).groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000


def parse(path: Path):
    raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    cues = []
    for block in raw.strip().split("\n\n"):
        lines = [l for l in block.split("\n") if l.strip()]
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        a, b = lines[1].split(" --> ")
        cues.append((sec(a), sec(b), " ".join(lines[2:])))
    return cues


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="阅读速度分布分析")
    ap.add_argument("sub_dir")
    ap.add_argument("--lang", default="en", choices=["en", "ja"])
    args = ap.parse_args()

    limit = 13.0 if args.lang == "ja" else 22.0
    sub_dir = Path(args.sub_dir)
    all_cps: list[float] = []
    worst: list[tuple[float, float, str, str]] = []  # cps, dur, stem, text
    per_file_max = []
    for p in sorted(sub_dir.rglob("*.srt")):
        cues = parse(p)
        if not cues:
            continue
        cps_list = []
        for a, b, txt in cues:
            n = len(txt.replace(" ", ""))
            dur = b - a
            if dur <= 0.01:
                continue
            cps = n / dur
            cps_list.append(cps)
            all_cps.append(cps)
            worst.append((cps, dur, p.stem, txt))
        per_file_max.append((max(cps_list), p.stem, len(cues)))

    all_cps.sort()

    def pct(x: float) -> float:
        return all_cps[min(len(all_cps) - 1, int(len(all_cps) * x))]

    print(f"总 cue 数: {len(all_cps)}")
    print(
        "字/秒分布  中位 {0:.1f}   p75 {1:.1f}   p90 {2:.1f}   p95 {3:.1f}   p99 {4:.1f}   max {5:.1f}".format(
            pct(0.5), pct(0.75), pct(0.90), pct(0.95), pct(0.99), all_cps[-1]
        )
    )
    over = [c for c in all_cps if c > limit]
    print(f"超过 {limit:g} 字/秒的 cue: {len(over)} / {len(all_cps)} ({len(over)/len(all_cps):.1%})")

    print("\n=== 最快的 15 条（看是真问题还是超短 cue）===")
    worst.sort(key=lambda x: -x[0])
    for cps, dur, stem, txt in worst[:15]:
        flag = "  <-- 极短" if dur < 1.0 else ""
        print(f"  {cps:6.1f} 字/秒  {dur:5.2f}s  [{stem}] {txt[:60]}{flag}")

    print("\n=== 每支最长 cue 的 CPS 分布（前 8 高）===")
    for cps, stem, n in sorted(per_file_max, key=lambda x: -x[0])[:8]:
        print(f"  {cps:6.1f} 字/秒  {n:4d} 条  {stem}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
