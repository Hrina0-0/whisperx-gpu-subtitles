#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""逐字漂移测量：把「faster-whisper 的 DTW 词级时间」和「wav2vec2 对齐后的时间」
按**文本**对齐后逐字比较，量化 wav2vec2 强制对齐到底把每个字挪了多少秒。

为什么要按文本对齐：日语对齐后是**逐字**输出（1803 个字），
而 faster-whisper 给的是**分词**结果（1332 个词），按下标配对会错位。

用法：
    .\\.venv\\Scripts\\python.exe test\\measure_char_drift.py test\\baseline
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
import unicodedata
from pathlib import Path

import numpy as np


def norm(ch: str) -> str:
    """归一化：去掉空白，统一全角/半角标点，便于比对。"""
    if ch.isspace():
        return ""
    ch = unicodedata.normalize("NFKC", ch)
    return ch


def build_char_timeline(items):
    """items: [(text, start, end)] → (字符串, [(char_index, start, end)])"""
    buf = []
    spans = []
    for text, s, e in items:
        for ch in text:
            c = norm(ch)
            if not c:
                continue
            buf.append(c)
            spans.append((len(buf) - 1, s, e))
    return "".join(buf), spans


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--show", type=int, default=25, help="显示最大的 N 处")
    args = ap.parse_args()

    d = Path(args.dir)
    asr = json.loads((d / "asr.json").read_text(encoding="utf-8"))
    atoms = json.loads((d / "atoms.json").read_text(encoding="utf-8"))

    # --- ASR 侧：按词展开成字符 ---
    asr_items = []
    for seg in asr["segments"]:
        for w in seg.get("words") or []:
            asr_items.append((w.get("word") or "", float(w["start"]), float(w["end"])))
    a_txt, a_span = build_char_timeline(asr_items)

    # --- 对齐侧：atoms ---
    b_items = [(a["text"], float(a["start"]), float(a["end"])) for a in atoms]
    b_txt, b_span = build_char_timeline(b_items)

    print(f"[measure] ASR 字符 {len(a_txt)}，对齐字符 {len(b_txt)}")
    sm = difflib.SequenceMatcher(None, a_txt, b_txt, autojunk=False)
    ops = sm.get_opcodes()
    same = sum(o[2] - o[1] for o in ops if o[0] == "equal")
    print(f"[measure] 文本相似度 {same / max(1, len(b_txt)) * 100:.2f}%")

    # --- 逐字求差 ---
    deltas = []
    for tag, i1, i2, j1, j2 in ops:
        if tag != "equal":
            continue
        for k in range(i2 - i1):
            ai = i1 + k
            bj = j1 + k
            if ai >= len(a_span) or bj >= len(b_span):
                continue
            a_s, a_e = a_span[ai][1], a_span[ai][2]
            b_s, b_e = b_span[bj][1], b_span[bj][2]
            deltas.append((b_s - a_s, b_e - a_e, b_s, b_txt[bj]))

    if not deltas:
        print("[measure] 没有可比的字符")
        return 1

    d0 = np.array([x[0] for x in deltas])
    d1 = np.array([x[1] for x in deltas])
    print(f"\n[measure] 对齐后起点 − ASR 起点：均值 {d0.mean():+.3f}s  中位 {np.median(d0):+.3f}s  "
          f"标准差 {d0.std():.3f}s")
    print(f"[measure] 对齐后终点 − ASR 终点：均值 {d1.mean():+.3f}s  中位 {np.median(d1):+.3f}s  "
          f"标准差 {d1.std():.3f}s")

    for lo, hi, label in ((-1.0, -0.3, "提前 >0.3s"), (0.3, 1.0, "滞后 >0.3s"), (1.0, 1e9, "滞后 >1.0s")):
        n = int(np.sum((d0 > lo) & (d0 < hi)))
        print(f"[measure] 起点{label}: {n} 字 ({n / len(deltas) * 100:.1f}%)")

    print(f"\n=== 位移最大的 {args.show} 处（按 |Δ起点| 排序）===")
    print(f"{'Δ起点':>8} {'Δ终点':>8} {'对齐时间':>9}  字")
    for d_start, d_end, t, ch in sorted(deltas, key=lambda x: -abs(x[0]))[: args.show]:
        print(f"{d_start:+8.2f} {d_end:+8.2f} {t:9.2f}  {ch}")

    # --- 累计漂移曲线：每 10 秒一段的平均位移 ---
    print("\n=== 分段平均位移（每 10 秒）===")
    for k in range(0, 200, 10):
        sel = [x for x in deltas if k <= x[2] < k + 10]
        if sel:
            arr = np.array([x[0] for x in sel])
            print(f"   {k:3d}-{k + 10:3d}s  n={len(sel):4d}  Δ起点均值 {arr.mean():+7.3f}s  "
                  f"中位 {np.median(arr):+7.3f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
