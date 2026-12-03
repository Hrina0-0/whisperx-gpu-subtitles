#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""模型加载耗时剖析：到底慢在读盘、反序列化，还是搬上显卡。

用法：
    .\\.venv\\Scripts\\python.exe test\\profile_load.py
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


def main() -> int:
    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    t = time.time()
    processor = Wav2Vec2Processor.from_pretrained(
        str(ROOT / "models/wav2vec2-large-xlsr-53-japanese"), local_files_only=True
    )
    print(f"[p] processor            {time.time() - t:6.2f}s")

    t = time.time()
    model = Wav2Vec2ForCTC.from_pretrained(
        str(ROOT / "models/wav2vec2-large-xlsr-53-japanese"), local_files_only=True
    )
    print(f"[p] from_pretrained      {time.time() - t:6.2f}s")

    t = time.time()
    model = model.to("cuda").eval()
    torch.cuda.synchronize()
    print(f"[p] .to(cuda)            {time.time() - t:6.2f}s")

    t = time.time()
    from faster_whisper import WhisperModel

    m = WhisperModel(str(ROOT / "models/large-v3-turbo"), device="cuda", compute_type="float16")
    print(f"[p] WhisperModel(CT2)    {time.time() - t:6.2f}s")

    t = time.time()
    feats = m.feature_extractor(__import__("numpy").zeros(16000, dtype="float32"))
    print(f"[p] feature_extractor    {time.time() - t:6.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
