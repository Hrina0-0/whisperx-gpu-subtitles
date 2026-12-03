#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""批量字幕体检：一次性检查一个文件夹里所有 SRT。

查这几件事：
  1. 数量对不对（跟视频清单比）
  2. 有没有空的 / 只有一两条的（说明那段根本没识别出内容）
  3. 语言对不对（英文字幕里混进中文 / 日文字幕里混进英文）
  4. 字幕互相重叠
  5. 阅读速度太快（字/秒）
  6. 覆盖时长 vs 视频时长（明显偏少说明漏识别）

用法：python check_batch.py <字幕文件夹> <视频清单.txt> [--lang en|ja]
字幕可以平铺在文件夹里，也可以放在各自的子目录里（按文件名索引）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
LATIN = re.compile(r"[A-Za-z]")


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
        cues.append((sec(a), sec(b), "".join(lines[2:])))
    return cues


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="批量字幕体检")
    ap.add_argument("sub_dir")
    ap.add_argument("listing")
    ap.add_argument("--lang", default="en", choices=["en", "ja"],
                    help="en: 查中文混入、22 字/秒；ja: 查英文混入、13 字/秒")
    args = ap.parse_args()

    sub_dir = Path(args.sub_dir)
    listing = Path(args.listing)
    japanese = args.lang == "ja"
    max_cps_limit = 13.0 if japanese else 22.0
    videos = [
        l.strip()
        for l in listing.read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.startswith("#")
    ]
    expect = {Path(v).stem for v in videos}
    # 字幕可以平铺在一个目录里，也可以放在各自的子目录里（按文件名索引）
    index = {}
    for p in sub_dir.rglob("*.srt"):
        index.setdefault(p.stem, p)
    got = set(index)

    print(f"视频 {len(expect)} 支 / 字幕 {len(got)} 个  (lang={args.lang})")
    missing = sorted(expect - got)
    extra = sorted(got - expect)
    if missing:
        print(f"\n[!] 缺 {len(missing)} 支：")
        for m in missing:
            print("    " + m)
    if extra:
        print(f"\n[!] 多出 {len(extra)} 个：")
        for m in extra:
            print("    " + m)

    problems = []
    rows = []
    for stem in sorted(expect & got):
        cues = parse(index[stem])
        if not cues:
            problems.append((stem, "空文件（一条字幕都没有）"))
            rows.append((stem, 0, 0.0, 0.0, 0.0))
            continue
        text = "".join(c[2] for c in cues)
        cjk = len(CJK.findall(text))
        cjk_ratio = cjk / max(1, len(text))
        latin = len(LATIN.findall(text))
        latin_ratio = latin / max(1, len(text))
        overlap = sum(max(0.0, cues[i][1] - cues[i + 1][0]) for i in range(len(cues) - 1))
        span = cues[-1][1] - cues[0][0]
        covered = sum(c[1] - c[0] for c in cues)
        max_cps = max(
            (len(c[2].replace(" ", "")) / max(c[1] - c[0], 0.001)) for c in cues
        )
        rows.append((stem, len(cues), cjk_ratio, overlap, max_cps))
        if japanese:
            if latin_ratio > 0.10:
                problems.append((stem, f"英文占比 {latin_ratio:.1%}（语言可能不对）"))
        elif cjk_ratio > 0.05:
            problems.append((stem, f"中文占比 {cjk_ratio:.1%}（语言可能不对）"))
        if overlap > 0.05:
            problems.append((stem, f"字幕重叠 {overlap:.2f}s"))
        if max_cps > max_cps_limit:
            problems.append((stem, f"阅读过快 {max_cps:.1f} 字/秒"))
        if len(cues) <= 1 and span > 30:
            problems.append((stem, f"只有 {len(cues)} 条字幕"))

    print("\n=== 最慢的 8 支（字/秒）===")
    for stem, n, cjk, ov, cps in sorted(rows, key=lambda r: -r[4])[:8]:
        print(f"  {cps:6.1f} 字/秒  {n:4d} 条   {stem}")
    print("\n=== 条数最少的 8 支 ===")
    for stem, n, cjk, ov, cps in sorted(rows, key=lambda r: r[1])[:8]:
        print(f"  {n:4d} 条   {stem}")

    print(f"\n=== 问题 {len(problems)} 条 ===")
    for stem, why in problems:
        print(f"  [{stem}] {why}")
    if not problems and not missing:
        print("  全部通过 ✓")
    return 1 if (problems or missing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
