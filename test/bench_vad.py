#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VAD 后端基准 + 一致性校验（合一）。

silero 有两条完全不同的推理路径：
  * 流式：每 512 个采样点推一次，670 秒音频要推两万多次
  * 批量（sequence-onnx）：一次 ONNX 调用推几千帧

这个脚本把两条路径 × 几个配置都跑一遍，既比速度也比区间边界。
**换后端前先跑这个**：区间差一个帧，识别块边界就会变。

用法：
    .\\.venv\\Scripts\\python.exe test\\bench_vad.py "视频.mp4" [--seconds 0]

输出：
    [b] 每个后端的耗时
    [c] 每个后端与基准（流式 torch）的区间差异
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "asr"
sys.path.insert(0, str(ROOT))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ONNX 与 TorchScript 的浮点误差，理论上只会差一个帧（32ms）
TOL = 0.10


def _diff(base, got):
    if len(base) != len(got):
        n = min(len(base), len(got))
        ds = max((abs(base[i][0] - got[i][0]) for i in range(n)), default=0.0)
        de = max((abs(base[i][1] - got[i][1]) for i in range(n)), default=0.0)
        return False, (
            f"段数 {len(base)} vs {len(got)}（差 {len(got) - len(base):+d}）"
            f"起点最大差 {ds:.4f}s 终点最大差 {de:.4f}s"
        )
    ds = max((abs(x[0] - y[0]) for x, y in zip(base, got)), default=0.0)
    de = max((abs(x[1] - y[1]) for x, y in zip(base, got)), default=0.0)
    ok = ds <= TOL and de <= TOL
    return ok, (
        f"段数 {len(base)}（一致）起点最大差 {ds:.4f}s 终点最大差 {de:.4f}s"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media", nargs="+")
    ap.add_argument("--seconds", type=float, default=0.0, help="只取前 N 秒，0 = 全片")
    args = ap.parse_args()

    import numpy as np
    import torch

    from whisperx.audio import load_audio

    from vad import SequenceOnnxVad, WhisperxSileroVad, _find_hub_dir

    hub = _find_hub_dir()
    assert hub is not None, "找不到 silero 本地缓存"

    failures = 0
    for media in args.media:
        src = Path(media).expanduser().resolve()
        audio = load_audio(str(src))
        if args.seconds > 0:
            audio = audio[: int(args.seconds * 16000)]
        audio_np = np.ascontiguousarray(audio, dtype=np.float32)
        frames = (len(audio_np) + 511) // 512
        print(f"\n=== {src.name}  ({len(audio_np) / 16000:.1f}s / {frames} 帧) ===")

        results: dict[str, tuple[list, float]] = {}

        # --- 流式 torch（换几个线程数）---
        for n in (1, 4):
            torch.set_num_threads(n)
            t = time.time()
            segs = WhisperxSileroVad(0.5, None, 30).segments(audio)
            dt = time.time() - t
            results[f"torch@{n}"] = (segs, dt)
            print(
                f"[b] {'torch-stream@' + str(n):22s} {dt:7.2f}s  "
                f"{dt / frames * 1000:6.3f} ms/帧  → {len(segs)} 段"
            )

        # --- 批量 sequence onnx（换几个块大小）---
        for mf in (512, 2048, 4096):
            torch.set_num_threads(4)
            fast = SequenceOnnxVad(hub, 0.5, None, 30, max_frames=mf)
            t = time.time()
            segs = fast.segments(audio)
            dt = time.time() - t
            results[f"seq@{mf}"] = (segs, dt)
            print(
                f"[b] {'seq-onnx@' + str(mf):22s} {dt:7.2f}s  "
                f"{dt / frames * 1000:6.3f} ms/帧  → {len(segs)} 段"
                f"  (推理调用 {frames // mf + 1} 次)"
            )

        # --- 一致性：以流式 torch@1 为基准 ---
        base = results["torch@1"][0]
        print("[c] 与流式 torch@1 的区间差异：")
        for key, (segs, dt) in results.items():
            ok, msg = _diff(base, segs)
            speed = results["torch@1"][1] / max(dt, 1e-6)
            flag = "✓" if ok else "✗"
            print(f"[c] {key:22s} {flag} {msg}  ({speed:.1f}×)")
            if not ok and key.startswith("seq"):
                failures += 1

    print("\n[ok] 全部通过" if not failures else f"\n[fail] {failures} 项不一致")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
