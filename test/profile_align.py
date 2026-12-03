#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""对齐阶段性能剖析：只跑词级对齐，用 cProfile 看清时间花在哪儿。

用法：
    .\\.venv\\Scripts\\python.exe test\\profile_align.py test\\baseline_vocaloid\\asr.json
"""

from __future__ import annotations

import argparse
import cProfile
import io
import json
import pstats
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("asr_json")
    ap.add_argument("--media", required=True, help="原视频（用于取音频）")
    args = ap.parse_args()

    import torch
    import whisperx

    blob = json.loads(Path(args.asr_json).read_text(encoding="utf-8"))
    segs = blob["segments"]
    print(f"[prof] ASR 段 {len(segs)}")

    audio = whisperx.load_audio(str(Path(args.media).expanduser().resolve()))
    print(f"[prof] 音频 {len(audio) / 16000:.1f}s")

    t = time.time()
    align_model, metadata = whisperx.load_align_model(
        language_code=blob.get("language", "ja"),
        device="cuda",
        model_name=str(ROOT / "models" / "wav2vec2-large-xlsr-53-japanese"),
        model_cache_only=True,
    )
    print(f"[prof] 对齐模型加载 {time.time() - t:.1f}s")

    # 复刻 transcribe.py 的窗口收紧逻辑
    pad = 0.5
    trimmed = []
    for seg in segs:
        ws = seg.get("words") or []
        t1, t2 = float(seg["start"]), float(seg["end"])
        if ws:
            t1 = max(0.0, float(ws[0]["start"]) - pad)
            t2 = float(ws[-1]["end"]) + pad
        trimmed.append({"text": seg["text"], "start": t1, "end": t2,
                        "avg_logprob": seg.get("avg_logprob")})

    t = time.time()
    pr = cProfile.Profile()
    pr.enable()
    aligned = whisperx.align(trimmed, align_model, metadata, audio, "cuda",
                             return_char_alignments=False)
    pr.disable()
    dt = time.time() - t
    print(f"[prof] 对齐 {len(trimmed)} 段用时 {dt:.1f}s（{dt / max(1, len(trimmed)) * 1000:.0f} ms/段）")

    s = io.StringIO()
    pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(28)
    print(s.getvalue())

    s2 = io.StringIO()
    pstats.Stats(pr, stream=s2).sort_stats("tottime").print_stats(20)
    print(s2.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
