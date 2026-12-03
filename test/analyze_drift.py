#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""漂移分析器：把三个时间轴叠在一起对比，找出「字幕比语音晚/早」发生在哪一步。

三份数据：
  1. ASR 词级时间戳（faster-whisper 的 DTW）      —— asr.json
  2. 对齐后的词级时间戳（wav2vec2 CTC 强制对齐）  —— atoms.json
  3. wav2vec2 逐帧语音概率（1-P(blank)）          —— w2v_speech.csv

输出：
  * 每个 ASR 段：段跨度 / 首词 / 末词，以及对齐前后首末词的位移
  * 每条字幕：起点距离「最近的语音起点」有多远（晚于起句 = 滞后）
  * 异常词：对齐后跨度异常长（吞了静音）的字

用法：
    .\\.venv\\Scripts\\python.exe test\\analyze_drift.py test\\baseline
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np


def load_speech_map(path: Path, thr: float = 0.5):
    """读 wav2vec2 逐帧语音概率 → 语音区间列表 [(s,e), ...]（毫秒级精度）。"""
    probs = []
    with path.open("r", encoding="utf-8") as f:
        next(f)
        for line in f:
            _, p = line.split(",")
            probs.append(float(p))
    probs = np.asarray(probs, dtype=np.float32)
    voiced = probs > thr
    regions = []
    i = 0
    n = len(voiced)
    while i < n:
        if voiced[i]:
            j = i
            while j + 1 < n and voiced[j + 1]:
                j += 1
            regions.append([i * 0.02, (j + 1) * 0.02])
            i = j + 1
        else:
            i += 1
    merged = []
    for r in regions:
        if merged and r[0] - merged[-1][1] < 0.25:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return merged, probs


def nearest_onset(t: float, regions):
    """离 t 最近的语音起点，以及 t 相对它的偏移（>0 = t 在起点之后 = 滞后）。"""
    best = None
    for s, e in regions:
        if s <= t <= e:
            return s, t - s
        if t < s:
            d = s - t
            if best is None or d < best[1]:
                best = (s, -d)
    return best if best else (None, None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", help="包含 asr.json / atoms.json / w2v_speech.csv 的目录")
    ap.add_argument("--late-thr", type=float, default=0.8, help="判定「滞后」的秒数")
    args = ap.parse_args()

    d = Path(args.dir)
    asr = json.loads((d / "asr.json").read_text(encoding="utf-8"))
    atoms = json.loads((d / "atoms.json").read_text(encoding="utf-8"))
    regions, probs = load_speech_map(d / "w2v_speech.csv")

    print(f"[analyze] wav2vec2 语音区间 {len(regions)} 段")
    print(f"[analyze] ASR 段 {len(asr['segments'])}，最终原子 {len(atoms)}")

    # ---- 1) 对齐前后对比：ASR 首末词 vs 对齐后首末词 ----
    # atoms 是按顺序铺平的，按 ASR 段重新分组
    ai = 0
    print("\n=== ASR 段 → 对齐后（首词/末词时间）===")
    print(f"{'#':>3} {'ASR段':>16} {'ASR首词':>9} {'对齐首词':>9} {'Δ首':>7} {'对齐末词':>9} {'Δ末':>7}  文字")
    deltas = []
    for k, seg in enumerate(asr["segments"]):
        ws = seg.get("words") or []
        if not ws:
            continue
        nxt = atoms[ai : ai + len(ws)]
        ai += len(ws)
        if len(nxt) != len(ws):
            print(f"{k:>3}  (原子数不匹配 {len(nxt)} vs {len(ws)})")
            continue
        a0 = float(ws[0]["start"])
        a1 = float(ws[-1]["end"])
        b0 = float(nxt[0]["start"])
        b1 = float(nxt[-1]["end"])
        deltas.append((b0 - a0, b1 - a1, k, seg["text"][:22]))
        print(
            f"{k:>3} {a0:7.2f}-{a1:7.2f} {a0:9.2f} {b0:9.2f} {b0 - a0:+7.2f} "
            f"{b1:9.2f} {b1 - a1:+7.2f}  {seg['text'][:22]}"
        )

    if deltas:
        d0 = np.array([x[0] for x in deltas])
        d1 = np.array([x[1] for x in deltas])
        print(f"\n[analyze] 对齐后首词相对 ASR 首词：均值 {d0.mean():+.2f}s  "
              f"中位 {np.median(d0):+.2f}s  最大 {d0.max():+.2f}s  最小 {d0.min():+.2f}s")
        print(f"[analyze] 对齐后末词相对 ASR 末词：均值 {d1.mean():+.2f}s  "
              f"中位 {np.median(d1):+.2f}s  最大 {d1.max():+.2f}s  最小 {d1.min():+.2f}s")

    # ---- 2) 字幕起点相对语音起点的滞后 ----
    print("\n=== 字幕起点 vs 最近的语音起点（正数 = 滞后）===")
    rows = []
    for a in atoms:
        onset, lag = nearest_onset(float(a["start"]), regions)
        if onset is None:
            continue
        rows.append((lag, float(a["start"]), a["text"]))
    rows.sort(reverse=True)
    print(f"[analyze] 原子起点落在语音区间内的比例："
          f"{sum(1 for r in rows if r[0] >= -0.05)}/{len(rows)}")
    print(f"[analyze] 起点滞后 > {args.late_thr}s 的原子：{sum(1 for r in rows if r[0] > args.late_thr)} 个")
    for lag, st, txt in rows[:15]:
        print(f"          滞后 {lag:+6.2f}s  t={st:7.2f}  {txt[:30]}")

    # ---- 3) 异常长的词（吞了静音）----
    print("\n=== 对齐后跨度异常的词（>1.2s）===")
    long_words = [(float(a["end"]) - float(a["start"]), float(a["start"]), a["text"])
                  for a in atoms if float(a["end"]) - float(a["start"]) > 1.2]
    long_words.sort(reverse=True)
    print(f"[analyze] 共 {len(long_words)} 个")
    for dur, st, txt in long_words[:20]:
        print(f"          {st:7.2f}s  跨度 {dur:5.2f}s  {txt[:30]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
