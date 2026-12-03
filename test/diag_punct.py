#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""定向诊断：日语标点的时间戳为什么比它后面的字还晚。

用法：python diag_punct.py <asr.json> <video.mp4> [窗口序号]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "asr"))

import aligner  # noqa: E402
import timeline  # noqa: E402
from timeline import Clip  # noqa: E402


def main() -> int:
    asr_json = Path(sys.argv[1])
    video = Path(sys.argv[2])
    target_win = int(sys.argv[3]) if len(sys.argv) > 3 else 0

    blob = json.loads(asr_json.read_text(encoding="utf-8"))
    segments = blob["segments"]
    regions = [(float(a), float(b)) for a, b in blob.get("speech_intervals", [])]
    clips = [Clip(start=float(c["start"]), end=float(c["end"]), regions=[]) for c in blob["clips"]]
    clip_of_segment = {}
    for i, seg in enumerate(segments):
        ci = seg.get("_clip", seg.get("clip"))
        try:
            ci = int(ci)
        except (TypeError, ValueError):
            continue
        if 0 <= ci < len(clips):
            clip_of_segment[i] = clips[ci]

    from whisperx.audio import load_audio

    audio = load_audio(str(video))

    windows = timeline.build_align_windows(
        segments, clip_of_segment, pad=0.30
    )
    w = windows[target_win]
    print(f"窗口 {target_win}: seg={w.get('seg')} [{w['start']:.3f}, {w['end']:.3f}]")
    print(f"  文本: {w['text']}")

    model, meta = aligner.load_align_model("ja", "cuda", None)
    dictionary = meta["dictionary"]
    blank_id = meta["blank_id"]
    print(f"  词表 {len(dictionary)} 项，blank_id={blank_id}")
    print(f"  '。' 在词表里: {'。' in dictionary} / 'A' 在词表里: {'A' in dictionary}")

    clean_char, clean_cdx = aligner._clean_char(w["text"], dictionary)
    unknown = [c for c in clean_char if c not in dictionary]
    print(f"  clean_char {len(clean_char)} 个，通配符 {len(unknown)} 个: {''.join(unknown)!r}")

    # 只跑这一个窗口
    f1 = max(0, int(w["start"] * 16000))
    f2 = min(len(audio), int(w["end"] * 16000))
    emissions = aligner._batch_emissions(
        model, [audio[f1:f2]], "cuda", 1, int(40.0 * 16000)
    )
    emission, _n = emissions[0]
    print(f"  emission {emission.shape}")

    if unknown:
        import numpy as np

        non_blank = np.ones(emission.shape[1], dtype=bool)
        non_blank[blank_id] = False
        wildcard = emission[:, non_blank].max(axis=1)
        emission = np.concatenate([emission, wildcard[:, None]], axis=1)
        wildcard_id = emission.shape[1] - 1
    else:
        wildcard_id = None
    dictionary_ids = [dictionary.get(c, wildcard_id) for c in clean_char]

    spans = aligner._force_align(emission, dictionary_ids, blank_id)
    print(f"  spans: {len(spans)} 个（token {len(dictionary_ids)} 个）")

    # 逐字符打印：原文下标 / token 下标 / span / 是否通配符
    t1, t2 = f1 / 16000, f2 / 16000
    n_frames = emission.shape[0]
    ratio = (t2 - t1) / max(1, n_frames - 1)
    print(f"\n  {'tok':>4} {'cdx':>4} {'字':>4} {'wild':>5} {'span':>12} {'start':>9} {'end':>9}")
    prev_start = -1.0
    for pos, cdx in enumerate(clean_char):
        sp = spans.get(pos)
        if sp is None:
            print(f"  {pos:>4} {cdx:>4} {clean_char[pos]:>4} {'':>5} {'--':>12}")
            continue
        st = t1 + sp[0] * ratio
        en = t1 + sp[1] * ratio
        flag = "  <== 倒序" if st < prev_start - 1e-9 else ""
        prev_start = max(prev_start, st)
        print(
            f"  {pos:>4} {cdx:>4} {clean_char[pos]:>4} "
            f"{'Y' if dictionary.get(clean_char[pos]) is None else '.':>5} "
            f"{str(sp):>12} {st:>9.3f} {en:>9.3f}{flag}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
