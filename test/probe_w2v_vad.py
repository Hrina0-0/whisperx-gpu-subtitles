#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用 wav2vec2 对齐模型自身的逐帧输出做「语音/非语音」判别。

为什么不用 silero：本项目的素材是**带背景音乐的讲解视频**，silero 会被音乐触发，
实测整片 99.5% 被判成语音，找不出任何「说话停下来的位置」。

wav2vec2 是 CTC 模型，每一帧给出「空白(非语音)」的 logits；把
1 - P(blank) 当作逐帧语音概率，对**音乐**基本不敏感、对**人声**敏感，
正好能给出「真正的说话区间」，而且这份计算在词级对齐时本来就要做。

用法：
    .\\.venv\\Scripts\\python.exe test\\probe_w2v_vad.py "视频.mp4" [--out 包络.csv]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent / "asr"
sys.path.insert(0, str(ROOT))

MODEL_DIR = ROOT / "models" / "wav2vec2-large-xlsr-53-japanese"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out", default=None, help="把逐帧语音概率写成 CSV")
    ap.add_argument("--win", type=float, default=30.0, help="推理窗口（秒）")
    ap.add_argument("--overlap", type=float, default=5.0, help="窗口重叠（秒）")
    ap.add_argument("--thr", type=float, default=0.5, help="判定为语音的概率阈值")
    ap.add_argument("--min-gap", type=float, default=1.0, help="算「长静音」的阈值（秒）")
    args = ap.parse_args()

    import torch
    import whisperx
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    audio = whisperx.load_audio(str(Path(args.media).expanduser().resolve()))
    sr = 16000
    print(f"[w2v] 时长 {len(audio) / sr:.2f}s, 设备 {dev}")

    processor = Wav2Vec2Processor.from_pretrained(str(MODEL_DIR))
    model = Wav2Vec2ForCTC.from_pretrained(str(MODEL_DIR)).to(dev).eval()
    blank_id = model.config.pad_token_id if model.config.pad_token_id is not None else 0
    # HF 的 Wav2Vec2ForCTC 用 config.pad_token_id 作为 CTC blank
    blank_id = int(model.config.pad_token_id) if model.config.pad_token_id is not None else 0

    win = int(args.win * sr)
    hop = int((args.win - args.overlap) * sr)
    probs = np.zeros(len(audio) // 320 + 1, dtype=np.float32)  # 每帧 20ms
    counts = np.zeros_like(probs)

    with torch.inference_mode():
        for start in range(0, len(audio), hop):
            end = min(len(audio), start + win)
            chunk = audio[start:end]
            if len(chunk) < 400:
                break
            inputs = processor(chunk, sampling_rate=sr, return_tensors="pt")
            logits = model(inputs.input_values.to(dev)).logits
            p = torch.softmax(logits, dim=-1)[0]
            speech = (1.0 - p[:, blank_id]).cpu().numpy()
            f0 = start // 320
            f1 = min(len(probs), f0 + len(speech))
            probs[f0:f1] += speech[: f1 - f0]
            counts[f0:f1] += 1
            if end >= len(audio):
                break

    valid = counts > 0
    probs[valid] /= counts[valid]
    probs[~valid] = 0.0

    voiced = probs > args.thr
    # 平滑：填掉短空洞、去掉短抖动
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
    merged = [r for r in merged if r[1] - r[0] >= 0.15]

    speech_total = sum(e - s for s, e in merged)
    dur = len(audio) / sr
    print(f"[w2v] 语音区间 {len(merged)} 段，总时长 {speech_total:.2f}s（占 {speech_total / dur * 100:.1f}%）")

    gaps = []
    for i in range(len(merged) - 1):
        gaps.append((merged[i][1], merged[i + 1][0], merged[i + 1][0] - merged[i][1]))
    long_gaps = [g for g in gaps if g[2] >= args.min_gap]
    print(f"[w2v] 静音 >= {args.min_gap}s 的间隔：{len(long_gaps)} 处")
    for gs, ge, g in long_gaps:
        print(f"       静音 {gs:8.2f} -> {ge:8.2f}  ({g:5.2f}s)   重新起句于 {ge:.2f}s")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            f.write("t,prob\n")
            for k, v in enumerate(probs):
                f.write(f"{k * 0.02:.3f},{v:.4f}\n")
        print(f"[w2v] 逐帧概率已写入 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
