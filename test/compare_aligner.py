#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""对齐器对比：自研 aligner vs whisperx.align()，用同一个窗口跑。

用法：
    .\\.venv\\Scripts\\python.exe test\\compare_aligner.py <video> <asr.json>
"""

from __future__ import annotations

import json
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

import numpy as np


def main() -> int:
    media = Path(sys.argv[1])
    asr_json = Path(sys.argv[2])

    import torch
    import whisperx
    from whisperx.audio import load_audio

    from aligner import align_windows, load_align_model, resolve_align_model_dir

    blob = json.loads(asr_json.read_text(encoding="utf-8"))
    segs = blob["segments"]
    audio = load_audio(str(media))
    lang = blob.get("language", "ja")

    mdir = resolve_align_model_dir(lang, ROOT, None)
    model, meta = load_align_model(lang, "cuda", mdir)
    print(f"[t] 模型 {mdir} blank_id={meta['blank_id']} vocab={meta['vocab_size']}")

    # 第 1 段
    seg = segs[0]
    words = seg.get("words") or []
    w0 = float(words[0]["start"]) - 0.3
    w1 = float(words[-1]["end"]) + 0.3
    print(f"[t] 段0 {seg['start']:.2f}-{seg['end']:.2f}  窗口 {w0:.2f}-{w1:.2f}  文字 {seg['text'][:30]}")

    # --- 自研 ---
    t = time.time()
    out = align_windows(
        [{"text": seg["text"], "start": w0, "end": w1}], model, meta, audio,
        device="cuda", batch_size=1,
    )
    print(f"\n[自研] {len(out)} 词，用时 {time.time() - t:.2f}s")
    for w in out[:10]:
        print(f"      {w['start']:8.2f} -> {w['end']:8.2f}  {w['word']!r}")

    # --- whisperx 原版 ---
    import whisperx.alignment as wxa

    t = time.time()
    res = wxa.align(
        [{"text": seg["text"], "start": w0, "end": w1, "avg_logprob": None}],
        model, meta, audio, "cuda", return_char_alignments=False,
    )
    print(f"\n[whisperx] 用时 {time.time() - t:.2f}s")
    ws = res["word_segments"]
    for w in ws[:10]:
        print(f"      {w.get('start', -1):8.2f} -> {w.get('end', -1):8.2f}  {w.get('word', '')!r}")

    # --- 直接看 emission 的 blank 概率分布 ---
    print("\n[检查] 窗口前 5 秒 vs 后 5 秒的 blank 概率")
    f1 = max(0, int(w0 * 16000))
    f2 = min(len(audio), int(w1 * 16000))
    seg_audio = audio[f1:f2]
    with torch.inference_mode():
        inputs = torch.from_numpy(seg_audio).unsqueeze(0).to("cuda")
        logits = model(inputs).logits
        p = torch.softmax(logits, dim=-1)[0]
        blank = p[:, meta["blank_id"]].cpu().numpy()
    print(f"   帧数 {blank.shape[0]}  blank 概率 均值 {blank.mean():.3f}  中位 {np.median(blank):.3f}")
    print(f"   前 1/3 均值 {blank[: len(blank) // 3].mean():.3f}   后 1/3 均值 {blank[2 * len(blank) // 3 :].mean():.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
