#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ctranslate2 模型加载太慢？把 float32 权重预先转成 float16 存盘。

【这是一个还没接进主流程的实验脚本 —— 跑之前先看这里】

现象：ctranslate2 读 1.5GB 的 float32 CT2 权重要 **16~19 秒**
（连 device='cpu' 也一样，所以瓶颈是它自己解析二进制，不是显卡）。

猜想：权重在显卡上本来就是按 float16 跑的（compute_type=float16），
那把磁盘上的权重也存成 float16，
  * 文件小一半（1.5GB → 0.8GB）
  * 加载时间减半
  * 权重数值不变（fp32→fp16 的舍入本来就发生在加载时）

这个脚本做三件事：
  1. 转换出 models/large-v3-turbo-fp16
  2. 比两个目录的加载耗时
  3. 用同一段音频跑两遍识别，逐字比对输出是否完全一致

注意：第 3 步的「完全一致」是这套方案的**前提**。只要有一行对不上，
就别用转换后的模型 —— 转成 float16 再退回 float32 未必和原来逐位相同。

用法：
    .\\.venv\\Scripts\\python.exe test\\bench_model_load.py "视频.mp4"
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

SRC = ROOT / "models" / "large-v3-turbo"
DST = ROOT / "models" / "large-v3-turbo-fp16"


def convert() -> None:
    import ctranslate2

    if DST.exists() and any(DST.iterdir()):
        print(f"[m] 已存在，跳过转换：{DST}")
        return
    print(f"[m] 转换 {SRC.name} → {DST.name}（float16）...")
    t = time.time()
    ctranslate2.converters.convert_model(
        str(SRC), str(DST), quantization="float16", force=True
    )
    print(f"[m] 转换完成，用时 {time.time() - t:.1f}s")


def load_time(path: Path, compute_type: str) -> float:
    from faster_whisper import WhisperModel

    t = time.time()
    WhisperModel(str(path), device="cuda", compute_type=compute_type)
    return time.time() - t


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    args = ap.parse_args()

    convert()

    print("\n[m] 加载耗时：")
    t32 = load_time(SRC, "float16")
    print(f"[m] float32 权重 + float16 计算  {t32:6.2f}s")
    t16 = load_time(DST, "float16")
    print(f"[m] float16 权重 + float16 计算  {t16:6.2f}s   （快 {t32 / max(t16, 1e-6):.2f}×）")

    # ---- 输出是否一致 ----
    from faster_whisper import WhisperModel
    from faster_whisper.tokenizer import Tokenizer
    from whisperx.audio import load_audio

    audio = load_audio(str(Path(args.media).expanduser().resolve()))
    outs = {}
    for tag, path in (("fp32", SRC), ("fp16", DST)):
        model = WhisperModel(str(path), device="cuda", compute_type="float16")
        feats = model.feature_extractor(audio)
        tok = Tokenizer(
            model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language="ja"
        )
        segs, info = model.transcribe(audio, language="ja", beam_size=5)
        outs[tag] = [(round(s.start, 3), round(s.end, 3), s.text) for s in segs]
        print(f"[m] {tag}: {len(outs[tag])} 段")
        del model

    a, b = outs["fp32"], outs["fp16"]
    if len(a) != len(b):
        print(f"[m] ✗ 段数不同：{len(a)} vs {len(b)}")
        return 1
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    print(f"[m] 完全不同的段：{len(diff)}/{len(a)}")
    for x, y in diff[:5]:
        print(f"     fp32 {x}")
        print(f"     fp16 {y}")
    print("[m] ✓ 输出完全一致" if not diff else "[m] 输出有差异")
    return 0 if not diff else 1


if __name__ == "__main__":
    sys.exit(main())
