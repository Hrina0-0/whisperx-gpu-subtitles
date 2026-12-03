#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""时间轴探针：把音频的 VAD 语音区间 / 静音间隔 / 「重新起句」点打印出来。

用途（开发期）：
  * 找出「长静音之后重新起句」的位置 —— 这就是用户遇到漂移的地方；
  * 为回归测试挑选样本片段。

用法：
    .\\.venv\\Scripts\\python.exe test\\probe_timeline.py "视频.mp4" [--min-gap 1.0]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# 控制台强制 UTF-8，避免 Windows 默认 GBK 码页把中文/日文输出成乱码
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent / "asr"
sys.path.insert(0, str(ROOT))


def _build_silero_vad(vad_onset: float, vad_offset: float, chunk_size: int):
    """与 transcribe.py 相同：从本地 torch.hub 缓存加载 silero，不联网。"""
    import torch
    from whisperx.vads.silero import Silero

    hub_dir = Path(torch.hub.get_dir())
    local = next(
        (p for p in sorted(hub_dir.glob("snakers4_silero-vad*")) if (p / "hubconf.py").exists()),
        None,
    )
    if local is None:
        return None
    orig_load = torch.hub.load

    def _patched(*a, **kw):
        if kw.get("repo_or_dir") in ("snakers4/silero-vad", "snakers4/silero-vad:master"):
            kw = dict(kw)
            kw.pop("repo_or_dir", None)
            kw.pop("source", None)
            return orig_load(repo_or_dir=str(local), source="local", *a, **kw)
        return orig_load(*a, **kw)

    torch.hub.load = _patched
    try:
        return Silero(vad_onset=vad_onset, vad_offset=vad_offset, chunk_size=chunk_size)
    finally:
        torch.hub.load = orig_load


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--min-gap", type=float, default=1.0, help="算「长静音」的阈值（秒）")
    ap.add_argument("--vad-onset", type=float, default=0.5)
    ap.add_argument("--vad-offset", type=float, default=0.363)
    ap.add_argument("--chunk-size", type=int, default=30)
    args = ap.parse_args()

    import whisperx

    audio = whisperx.load_audio(str(Path(args.media).expanduser().resolve()))
    dur = len(audio) / 16000
    print(f"[probe] {Path(args.media).name}  时长 {dur:.2f}s")

    vad = _build_silero_vad(args.vad_onset, args.vad_offset, args.chunk_size)
    segs = vad({"waveform": audio, "sample_rate": 16000})
    iv = [(float(s.start), float(s.end)) for s in segs]
    print(f"[probe] VAD 语音区间 {len(iv)} 段")

    # 相邻区间之间的静音
    gaps = []
    for i in range(len(iv) - 1):
        g = iv[i + 1][0] - iv[i][1]
        gaps.append((iv[i][1], iv[i + 1][0], g))

    speech_total = sum(e - s for s, e in iv)
    print(f"[probe] 语音总时长 {speech_total:.2f}s（占 {speech_total / dur * 100:.1f}%）")
    print(f"[probe] 静音总时长 {dur - speech_total:.2f}s")

    long_gaps = [g for g in gaps if g[2] >= args.min_gap]
    print(f"[probe] 静音 >= {args.min_gap}s 的间隔：{len(long_gaps)} 处")
    for gs, ge, g in long_gaps:
        print(f"        静音 {gs:8.2f} -> {ge:8.2f}  ({g:5.2f}s)   重新起句于 {ge:.2f}s")

    if gaps:
        worst = max(gaps, key=lambda x: x[2])
        print(f"[probe] 最长静音 {worst[2]:.2f}s @ {worst[0]:.2f}->{worst[1]:.2f}")

    # 语音块（把间隔 < min_gap 的合并）
    runs = []
    cs, ce = iv[0]
    for s, e in iv[1:]:
        if s - ce < args.min_gap:
            ce = e
        else:
            runs.append((cs, ce))
            cs, ce = s, e
    runs.append((cs, ce))
    print(f"[probe] 连续说话块（间隔<{args.min_gap}s 视为连续）：{len(runs)} 段")
    over = [r for r in runs if r[1] - r[0] > 20]
    print(f"[probe] 其中超过 20s 的长块：{len(over)} 段")
    for s, e in over:
        print(f"        {s:8.2f} -> {e:8.2f}  ({e - s:5.2f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
