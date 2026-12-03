#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""比对「ASR 自带词级时间」和「字幕里的时间」，找出对齐漂移/压缩的起点。

思路：
  ASR 原文（faster-whisper 的词时间）和字幕文本是同一串字。
  把两边都去掉空白后逐字对齐，就能把字幕的每个字映射回 ASR 的时间轴，
  再算出「字幕时间 - ASR 时间」的差值序列。
  差值突然变大的地方 = 对齐把后面压缩/推后的起点。

用法：python drift_map.py <asr.json> <subtitle.srt>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def sec(t: str) -> float:
    h, mi, s, ms = TS.match(t.strip()).groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000


def read_srt(path: Path):
    cues = []
    for b in path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip().split("\n\n"):
        lines = [x for x in b.split("\n") if x.strip()]
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        a, c = lines[1].split(" --> ")
        cues.append((sec(a), sec(c), "".join(lines[2:])))
    return cues


def main() -> int:
    asr_path = Path(sys.argv[1])
    srt_path = Path(sys.argv[2])
    if asr_path.is_dir():
        # 目录模式：ASR 缓存目录 + 字幕根目录（字幕可能在各自子目录里）
        hits = sorted(asr_path.glob("*.asr.json"))
        if not hits:
            print("ASR 缓存目录里没有 .asr.json")
            return 1
        asr_path = hits[0]
    if srt_path.is_dir():
        stem = asr_path.name[: -len(".asr.json")]
        srt_hits = [p for p in srt_path.rglob("*.srt") if p.stem == stem]
        if not srt_hits:
            print(f"没找到 {stem}.srt")
            return 1
        srt_path = srt_hits[0]
    blob = json.loads(asr_path.read_text(encoding="utf-8"))
    cues = read_srt(srt_path)

    # ASR 侧：每个字的时间（词内均匀摊）
    asr_chars: list[tuple[str, float, float]] = []
    for s in blob["segments"]:
        for w in s.get("words") or []:
            txt = (w.get("word") or w.get("text") or "")
            if not txt:
                continue
            st, en = float(w.get("start", 0)), float(w.get("end", 0))
            n = len(txt)
            step = (en - st) / n if n else 0.0
            for i, ch in enumerate(txt):
                asr_chars.append((ch, st + i * step, st + (i + 1) * step))
    asr_chars = [c for c in asr_chars if not c[0].isspace()]
    asr_txt = "".join(c[0] for c in asr_chars)

    # 字幕侧：每个字的时间（cue 内均匀摊）
    sub_chars: list[tuple[str, float, float]] = []
    for a, b, txt in cues:
        n = len(txt)
        step = (b - a) / n if n else 0.0
        for i, ch in enumerate(txt):
            sub_chars.append((ch, a + i * step, a + (i + 1) * step))
    sub_txt = "".join(c[0] for c in sub_chars)

    print(f"ASR 字数 {len(asr_txt)} / 字幕字数 {len(sub_txt)}")
    if asr_txt != sub_txt:
        i = 0
        while i < min(len(asr_txt), len(sub_txt)) and asr_txt[i] == sub_txt[i]:
            i += 1
        print(f"!! 文本不一致，首处差异在第 {i} 字")
        print("  ASR :", asr_txt[max(0, i - 30): i + 30])
        print("  字幕:", sub_txt[max(0, i - 30): i + 30])
        return 1

    # 逐字对齐后比较时间
    print("\n=== 每 20 字一次的 字幕时间 vs ASR时间（差值）===")
    rows = []
    for i in range(0, len(sub_chars), 20):
        chunk = sub_chars[i: i + 20]
        s_t = chunk[0][1]
        a_t = asr_chars[i][1]
        rows.append((i, s_t, a_t, s_t - a_t))
    for i, s_t, a_t, d in rows:
        flag = ""
        if abs(d) > 1.0:
            flag = "  <== 漂移"
        elif abs(d) > 0.4:
            flag = "  <-"
        print(f"  字{i:6d}  字幕 {s_t:8.2f}  ASR {a_t:8.2f}  差 {d:+7.2f}s{flag}")

    ds = [r[3] for r in rows]
    print(f"\n差值范围: {min(ds):+.2f} ~ {max(ds):+.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
