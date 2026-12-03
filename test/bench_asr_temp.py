#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A/B：ASR 的「温度回退」到底值不值那几秒。

faster-whisper 解码完会检查 avg_logprob / compression_ratio，
不合格就用更高的温度重解一遍（最多 6 次）。视频里有音乐/静音时回退很常见，
每次回退都是一次完整的重新解码。

这个脚本用同一份特征跑两遍：
  A = 完整温度列表（默认）
  B = 只用 temperature=0（不回退）
然后比耗时和文本差异。

用法：
    .\\.venv\\Scripts\\python.exe test\\bench_asr_temp.py "视频.mp4"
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    args = ap.parse_args()

    from faster_whisper import WhisperModel
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.transcribe import TranscriptionOptions
    from whisperx.audio import load_audio

    from timeline import build_clips, filter_regions
    from transcribe import DEFAULT_INITIAL_PROMPTS
    from vad import build_vad

    audio = load_audio(str(Path(args.media).expanduser().resolve()))
    regions = filter_regions(build_vad(0.5, None, 30).segments(audio), 0.8)[0]
    clips, _ = build_clips(regions, 30.0, 0.8)
    print(f"[a] {len(clips)} 个识别块，共 {len(audio) / 16000:.1f}s 音频")

    model = WhisperModel(str(ROOT / "models/large-v3-turbo"), device="cuda", compute_type="float16")
    feats = model.feature_extractor(audio)
    tok = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language="ja")

    def run(temps):
        opts = TranscriptionOptions(
            beam_size=5,
            best_of=5,
            patience=1,
            length_penalty=1,
            repetition_penalty=1,
            no_repeat_ngram_size=0,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
            compression_ratio_threshold=2.4,
            condition_on_previous_text=False,
            prompt_reset_on_temperature=0.5,
            temperatures=temps,
            initial_prompt=DEFAULT_INITIAL_PROMPTS["ja"],
            suppress_blank=True,
            suppress_tokens=[-1],
            without_timestamps=False,
            max_initial_timestamp=0.0,
            word_timestamps=True,
            prepend_punctuations="\"'“¿([{-",
            append_punctuations="\"'.。,，!！?？:：”)]}、",
            multilingual=False,
            max_new_tokens=None,
            clip_timestamps="0",
            hallucination_silence_threshold=None,
        )
        t = time.time()
        segs = []
        for c in clips:
            opts.clip_timestamps = f"{c.start:.3f},{c.end:.3f}"
            for s in model.generate_segments(feats, tok, opts, False):
                segs.append((round(s.start, 2), round(s.end, 2), (s.text or "").strip()))
        return segs, time.time() - t

    a_segs, a_t = run([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    print(f"[a] 完整温度列表  {a_t:6.2f}s  → {len(a_segs)} 段")
    b_segs, b_t = run([0.0])
    print(f"[b] 只用温度 0    {b_t:6.2f}s  → {len(b_segs)} 段")
    print(f"[b] 差异：快 {a_t / max(b_t, 1e-6):.2f}×，段数 {len(a_segs)} vs {len(b_segs)}")

    if len(a_segs) == len(b_segs):
        diff = [(x, y) for x, y in zip(a_segs, b_segs) if x[2] != y[2]]
        print(f"[b] 文本不同的段：{len(diff)}/{len(a_segs)}")
        for x, y in diff[:8]:
            print(f"     A {x}")
            print(f"     B {y}")
    else:
        print("[b] 段数不同，逐条对比前 10 段：")
        for x, y in list(zip(a_segs, b_segs))[:10]:
            flag = "  " if x[2] == y[2] else "≠ "
            print(f"   {flag}A {x}")
            if x[2] != y[2]:
                print(f"     B {y}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
