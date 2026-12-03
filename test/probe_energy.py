#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""音频结构探针：RMS 能量包络 + 静音候选 + 突变点。

用来在没有可靠语音标注时，判断「音频里到底哪里有说话、哪里是纯音乐/静音」。

用法：
    .\\.venv\\Scripts\\python.exe test\\probe_energy.py "视频.mp4" [--out 包络.csv]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent / "asr"
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out", default=None, help="把包络写成 CSV")
    ap.add_argument("--frame-ms", type=int, default=100)
    ap.add_argument("--noise-floor-db", type=float, default=None,
                    help="手动指定噪声底(dBFS)，不给就取 10 分位")
    args = ap.parse_args()

    import whisperx

    audio = whisperx.load_audio(str(Path(args.media).expanduser().resolve()))
    sr = 16000
    frame = max(1, int(sr * args.frame_ms / 1000))
    n = len(audio) // frame
    x = np.asarray(audio[: n * frame], dtype=np.float64).reshape(n, frame)
    rms = np.sqrt((x * x).mean(axis=1))
    db = 20 * np.log10(rms + 1e-12)

    floor = float(np.percentile(db, 10)) if args.noise_floor_db is None else args.noise_floor_db
    print(f"[energy] 噪声底 {floor:.1f} dBFS, 峰值 {db.max():.1f} dBFS, 中位 {np.median(db):.1f} dBFS")

    # 连续低于噪声底+8dB 的段 = 真正的静音
    quiet = db < floor + 8
    runs = []
    i = 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j + 1 < len(quiet) and quiet[j + 1]:
                j += 1
            runs.append((i * args.frame_ms / 1000, (j + 1) * args.frame_ms / 1000))
            i = j + 1
        else:
            i += 1
    runs = [r for r in runs if r[1] - r[0] >= 0.4]
    print(f"[energy] 疑似静音段（低于噪声底+8dB，持续>=0.4s）：{len(runs)} 处")
    for a, b in runs[:40]:
        print(f"          {a:8.2f} -> {b:8.2f}  ({b - a:5.2f}s)")

    # 分段统计：把明显更安静的区间列出来（可能是「说话停下来了只剩音乐」）
    print("[energy] 每 10 秒的均值/最低值：")
    step = int(10000 / args.frame_ms)
    for k in range(0, n, step):
        seg = db[k : k + step]
        if seg.size == 0:
            continue
        print(f"          {k * args.frame_ms / 1000:7.1f}s  mean {seg.mean():6.1f}  min {seg.min():6.1f}  max {seg.max():6.1f}")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            f.write("t,db\n")
            for k, v in enumerate(db):
                f.write(f"{k * args.frame_ms / 1000:.3f},{v:.2f}\n")
        print(f"[energy] 包络已写入 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
