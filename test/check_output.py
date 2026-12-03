#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""体检：字幕文本有没有丢字？时间轴有没有异常？

对比 asr.json（识别原文）和 subtitle.srt（成片字幕）：
  * 字数差得多 → 字幕缺点字（对齐阶段把字丢了）
  * 有字幕整条落在语音区间外 → 时间轴跑偏了

用法：
    .\\.venv\\Scripts\\python.exe test\\check_output.py <输出目录> [asr.json] [subtitle.srt]
"""

from __future__ import annotations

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
    d = Path(sys.argv[1])
    asr_name = sys.argv[2] if len(sys.argv) > 2 else "asr.json"
    srt_name = sys.argv[3] if len(sys.argv) > 3 else "subtitle.srt"
    blob = json.loads((d / asr_name).read_text(encoding="utf-8"))
    cues = read_srt(d / srt_name)
    iv = sorted((float(a), float(b)) for a, b in blob["speech_intervals"])

    asr_text = "".join(s.get("text") or "" for s in blob["segments"])
    srt_text = "".join(c[2] for c in cues)
    a = len(re.sub(r"\s", "", asr_text))
    b = len(re.sub(r"\s", "", srt_text))
    print(f"[o] ASR 原文 {a} 字 → 字幕 {b} 字，差 {b - a:+d}"
          f"（{100 * (b - a) / max(1, a):+.1f}%）")

    outside = [
        c for c in cues
        if not any(c[1] > r[0] and c[0] < r[1] for r in iv)
    ]
    print(f"[o] 字幕 {len(cues)} 条，整条落在语音区间外的 {len(outside)} 条")
    for c in outside[:5]:
        print(f"    {c[0]:8.2f}-{c[1]:8.2f}  {c[2][:36]}")

    holes = []
    for i in range(len(iv) - 1):
        gap = iv[i + 1][0] - iv[i][1]
        if gap < 1.0:
            continue
        T = iv[i + 1][0]
        if not any(c[0] <= T + 0.05 and c[1] > T for c in cues):
            holes.append((T, gap))
    print(f"[o] 重新起句点 {len(holes)} 处没有字幕盖住：")
    for T, gap in holes[:8]:
        print(f"    {T:8.2f}s  静音 {gap:.2f}s 后")
    return 0


if __name__ == "__main__":
    sys.exit(main())
