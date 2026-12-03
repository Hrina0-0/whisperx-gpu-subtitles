#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""对齐器单元对拍：numpy 版 trellis vs whisperx 的 torch 版，喂同一条 emission。

用法：
    .\\.venv\\Scripts\\python.exe test\\diff_trellis.py <video> <asr.json>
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
import torch


def main() -> int:
    media, asr_json = Path(sys.argv[1]), Path(sys.argv[2])

    from whisperx.audio import load_audio

    from aligner import _clean_char, _force_align, load_align_model, resolve_align_model_dir

    blob = json.loads(asr_json.read_text(encoding="utf-8"))
    seg = blob["segments"][0]
    audio = load_audio(str(media))
    lang = blob.get("language", "ja")

    mdir = resolve_align_model_dir(lang, ROOT, None)
    model, meta = load_align_model(lang, "cuda", mdir)
    dictionary = meta["dictionary"]
    blank_id = meta["blank_id"]

    ws = seg.get("words") or []
    w0 = float(ws[0]["start"]) - 0.3
    w1 = float(ws[-1]["end"]) + 0.3
    f1, f2 = max(0, int(w0 * 16000)), int(w1 * 16000)
    seg_audio = audio[f1:f2]

    with torch.inference_mode():
        logits = model(torch.from_numpy(seg_audio).unsqueeze(0).to("cuda")).logits
        emission_t = torch.log_softmax(logits, dim=-1)[0].float().cpu()
    emission = emission_t.numpy()
    T, V = emission.shape
    print(f"[t] 窗口 {w0:.2f}-{w1:.2f}  帧数 {T}  词表 {V}  blank_id {blank_id}")

    # blank 概率分布
    blank = np.exp(emission[:, blank_id])
    print(f"[t] blank 概率 均值 {blank.mean():.3f}  中位 {np.median(blank):.3f}  "
          f"前1/3 {blank[: T // 3].mean():.3f}  后1/3 {blank[2 * T // 3 :].mean():.3f}")

    clean_char, clean_cdx = _clean_char(seg["text"], dictionary)
    print(f"[t] 文字 {len(seg['text'])} 字，可对齐 {len(clean_char)} 字，"
          f"通配符 {sum(1 for c in clean_char if c not in dictionary)}")

    unknown = [c for c in clean_char if c not in dictionary]
    tokens = []
    if unknown:
        non_blank = np.ones(V, dtype=bool)
        non_blank[blank_id] = False
        wildcard = emission[:, non_blank].max(axis=1)
        emission = np.concatenate([emission, wildcard[:, None]], axis=1)
        wid = emission.shape[1] - 1
        tokens = [dictionary.get(c, wid) for c in clean_char]
    else:
        tokens = [dictionary[c] for c in clean_char]

    # ---- numpy 版 ----
    t = time.time()
    spans = _force_align(emission, tokens, blank_id)
    print(f"\n[numpy] 用时 {time.time() - t:.3f}s")
    if spans:
        ks = sorted(spans)
        print(f"   token 帧号（前 8）: {[(k, spans[k]) for k in ks[:8]]}")
        print(f"   token 帧号（后 8）: {[(k, spans[k]) for k in ks[-8:]]}")
        ratio = (w1 - w0) / max(1, T - 1)
        print(f"   ratio={ratio:.4f}s/帧")
        for k in ks[:6]:
            print(f"      字 {clean_char[k]!r} → {w0 + spans[k][0] * ratio:.2f}s")

    # ---- torch 版（whisperx 原样）----
    import whisperx.alignment as wxa

    emission_t2 = torch.from_numpy(emission)
    tokens_t = torch.tensor(tokens, dtype=torch.long)
    t = time.time()
    trellis = wxa.get_trellis(emission_t2, tokens_t, blank_id)
    path = wxa.backtrack(trellis, emission_t2, tokens_t, blank_id)
    print(f"\n[torch] 用时 {time.time() - t:.3f}s")
    if path is None:
        print("   backtrack 失败")
    else:
        segs = wxa.merge_repeats(path, clean_char)
        print(f"   字符段（前 8）: {[(s.label, s.start, s.end) for s in segs[:8]]}")
        print(f"   字符段（后 8）: {[(s.label, s.start, s.end) for s in segs[-8:]]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
