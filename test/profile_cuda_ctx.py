#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CUDA 上下文开销实验：ctranslate2 和 torch 抢同一个显卡，谁先上谁吃亏？

Windows 的 WDDM 驱动在多个 CUDA 上下文之间分时切换，
ctranslate2（识别）和 torch（对齐）各建一个上下文，可能互相拖慢。

用法：
    .\\.venv\\Scripts\\python.exe test\\profile_cuda_ctx.py [ct2_first|torch_first]
"""

from __future__ import annotations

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

ALIGN = ROOT / "models/wav2vec2-large-xlsr-53-japanese"
ASR = ROOT / "models/large-v3-turbo"


def load_ct2():
    from faster_whisper import WhisperModel

    t = time.time()
    m = WhisperModel(str(ASR), device="cuda", compute_type="float16")
    return m, time.time() - t


def load_torch():
    import torch
    from transformers import Wav2Vec2ForCTC

    t = time.time()
    model = Wav2Vec2ForCTC.from_pretrained(str(ALIGN), local_files_only=True)
    t1 = time.time()
    model = model.to("cuda").eval()
    torch.cuda.synchronize()
    return model, t1 - t, time.time() - t1


def main() -> int:
    order = sys.argv[1] if len(sys.argv) > 1 else "ct2_first"
    print(f"[x] 顺序: {order}")
    if order == "ct2_first":
        m, t = load_ct2()
        print(f"[x] CT2 模型加载        {t:6.2f}s")
        model, t1, t2 = load_torch()
        print(f"[x] torch from_pretrained {t1:6.2f}s")
        print(f"[x] torch .to(cuda)      {t2:6.2f}s")
    else:
        model, t1, t2 = load_torch()
        print(f"[x] torch from_pretrained {t1:6.2f}s")
        print(f"[x] torch .to(cuda)      {t2:6.2f}s")
        m, t = load_ct2()
        print(f"[x] CT2 模型加载        {t:6.2f}s")

    # 两个上下文都在之后，torch 再跑一次前向，看有没有被拖慢
    import torch

    torch.cuda.synchronize()
    t = time.time()
    with torch.no_grad():
        model(torch.zeros(1, 16000, device="cuda"))
    torch.cuda.synchronize()
    print(f"[x] torch 前向（两上下文都在）{time.time() - t:6.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
