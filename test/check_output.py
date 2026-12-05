#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""体检：字幕文本有没有丢字？时间轴有没有异常？

对比 asr.json（识别原文）和 subtitle.srt（成片字幕）：
  * 字数差得多 → 字幕缺点字（对齐阶段把字丢了）
  * 有字幕整条落在语音区间外 → 时间轴跑偏了

用法：
    .\\.venv\\Scripts\\python.exe test\\check_output.py <输出目录> [asr.json] [subtitle.srt]

退出码（2025-12 起不再永远是 0）：
    0 = 两条硬红线都没踩；1 = 踩了红线；2 = 文件读不了。
    硬红线一：字数差超过 ±1%；硬红线二：有字幕整条落在语音区间外。
    「重新起句点没有字幕盖住」只给 50 毫秒容差，真视频几十处都正常，不算红线。

加 --json 会多打一行 [json] {...}，方便脚本读取。
"""

from __future__ import annotations

import argparse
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

# 字数差的硬红线（百分比）
CHAR_DIFF_LIMIT = 1.0

# 明细最多列几处（总数照实报，别让人以为只检查了这么多）
HOLE_DETAIL_LIMIT = 20
OUTSIDE_DETAIL_LIMIT = 10


def parse_ts(m, i):
    h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
    return h * 3600 + mi * 60 + s + ms / 1000


def read_srt(path: Path):
    cues = []
    for b in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = [x for x in b.strip().split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = TS.search(lines[1])
        if not m:
            continue
        cues.append((parse_ts(m, 1), parse_ts(m, 5), " ".join(lines[2:])))
    return cues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("asr_name", nargs="?", default="asr.json")
    ap.add_argument("srt_name", nargs="?", default="subtitle.srt")
    ap.add_argument("--json", action="store_true", help="多打一行 [json] {...}")
    args = ap.parse_args()

    d = Path(args.dir)
    asr_path = d / args.asr_name
    srt_path = d / args.srt_name
    try:
        blob = json.loads(asr_path.read_text(encoding="utf-8"))
        cues = read_srt(srt_path)
    except (OSError, ValueError) as exc:
        print(f"[o] 读不了 {asr_path} 或 {srt_path}：{exc}", file=sys.stderr)
        return 2
    iv = sorted((float(a), float(b)) for a, b in blob["speech_intervals"])

    asr_text = "".join(s.get("text") or "" for s in blob["segments"])
    srt_text = "".join(c[2] for c in cues)
    a = len(re.sub(r"\s", "", asr_text))
    b = len(re.sub(r"\s", "", srt_text))
    pct = 100 * (b - a) / max(1, a)
    print(f"[o] ASR 原文 {a} 字 → 字幕 {b} 字，差 {b - a:+d}"
          f"（{pct:+.1f}%）")

    outside = [
        c for c in cues
        if not any(c[1] > r[0] and c[0] < r[1] for r in iv)
    ]
    print(f"[o] 字幕 {len(cues)} 条，整条落在语音区间外的 {len(outside)} 条")
    for c in outside[:OUTSIDE_DETAIL_LIMIT]:
        print(f"    {c[0]:8.2f}-{c[1]:8.2f}  {c[2][:36]}")
    if len(outside) > OUTSIDE_DETAIL_LIMIT:
        print(f"    …… 只列了前 {OUTSIDE_DETAIL_LIMIT} 条，"
              f"还有 {len(outside) - OUTSIDE_DETAIL_LIMIT} 条没列（总数 {len(outside)} 条）")

    holes = []
    for i in range(len(iv) - 1):
        gap = iv[i + 1][0] - iv[i][1]
        if gap < 1.0:
            continue
        T = iv[i + 1][0]
        if not any(c[0] <= T + 0.05 and c[1] > T for c in cues):
            holes.append((T, gap))
    print(f"[o] 重新起句点 {len(holes)} 处没有字幕盖住：")
    for T, gap in holes[:HOLE_DETAIL_LIMIT]:
        print(f"    {T:8.2f}s  静音 {gap:.2f}s 后")
    if len(holes) > HOLE_DETAIL_LIMIT:
        print(f"    …… 只列了前 {HOLE_DETAIL_LIMIT} 处，"
              f"还有 {len(holes) - HOLE_DETAIL_LIMIT} 处没列（总数 {len(holes)} 处）")

    bad = []
    if outside:
        bad.append(f"有 {len(outside)} 条字幕整条落在语音区间外")
    if abs(pct) > CHAR_DIFF_LIMIT:
        bad.append(f"字数差 {pct:+.1f}% 超过 ±{CHAR_DIFF_LIMIT:.0f}%")
    print("[o] 体检结论：" + ("有红线未通过（" + "；".join(bad) + "）" if bad else "通过"))

    if args.json:
        print("[json] " + json.dumps({
            "asr_chars": a,
            "srt_chars": b,
            "diff": b - a,
            "diff_pct": round(pct, 3),
            "cues": len(cues),
            "outside": len(outside),
            "holes": len(holes),
            "ok": not bad,
        }, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
