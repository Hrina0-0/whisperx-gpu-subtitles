#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""对齐阶段细查：哪些窗口的字对不上？为什么？

用 aligner 自己的统计接口，看每个窗口的「字数 / 帧数 / 对上几个字」。
  * 帧数远少于字数 → 窗口太短，CTC 排不下
  * 对上的字很少    → 窗口里的音频和文字根本不是一回事（伴奏/演示）

用法：
    .\\.venv\\Scripts\\python.exe test\\diag_align.py <asr.json> <视频>
"""

from __future__ import annotations

import argparse
import json
import sys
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
    ap.add_argument("media")
    args = ap.parse_args()

    from aligner import align_windows, load_align_model, resolve_align_model_dir
    from timeline import build_align_windows
    from transcribe import build_clips_from_dump
    from whisperx.audio import load_audio

    blob = json.loads(Path(args.asr_json).read_text(encoding="utf-8"))
    segments = blob["segments"]
    regions = [(float(a), float(b)) for a, b in blob["speech_intervals"]]
    clips = build_clips_from_dump(blob, [])
    clip_of_segment = {}
    for i, seg in enumerate(segments):
        ci = seg.get("clip")
        if ci is not None and 0 <= ci < len(clips):
            clip_of_segment[i] = clips[ci]
    windows = build_align_windows(segments, clip_of_segment, pad=0.30)
    audio = load_audio(str(Path(args.media).expanduser().resolve()))
    model, meta = load_align_model("ja", "cuda", resolve_align_model_dir("ja", ROOT, None))

    stats: list[dict] = []
    words = align_windows(windows, model, meta, audio, device="cuda", stats=stats)

    tot_chars = sum(s["chars"] for s in stats)
    tot_spans = sum(s["spans"] for s in stats)
    tot_text = sum(len(w["text"]) for w in windows)
    print(f"[d] {len(windows)} 个窗口，文本 {tot_text} 字，词表内 {tot_chars} 字")
    print(f"[d] 对上 {tot_spans} 字，丢 {tot_chars - tot_spans}"
          f"（{100 * (tot_chars - tot_spans) / max(1, tot_chars):.1f}%）")
    print(f"[d] 输出词数 {len(words)}")

    bad = sorted(
        (s for s in stats if s["spans"] < s["chars"]),
        key=lambda s: s["chars"] - s["spans"],
        reverse=True,
    )
    print(f"\n[d] 有问题的窗口 {len(bad)} 个：")
    print(f"    {'丢字':>6} {'字数':>5} {'帧':>5} {'帧/字':>6} {'时长':>6}  文本")
    for s in bad[:15]:
        ratio = s["frames"] / max(1, s["chars"])
        print(
            f"    {s['chars'] - s['spans']:6d} {s['chars']:5d} {s['frames']:5d}"
            f" {ratio:6.2f} {s['end'] - s['start']:6.2f}  {s['text']}"
        )

    # 再看这些段在 ASR 里的词级时间戳，和它所属的识别块对不对得上
    print("\n[d] 原始段的首尾词时间 vs 识别块边界：")
    for s in bad[:8]:
        seg = next((x for x in segments if s["text"][:12] in (x.get("text") or "")), None)
        if seg is None:
            continue
        ws = seg.get("words") or []
        if not ws:
            continue
        ci = seg.get("clip")
        cl = clips[ci] if ci is not None and ci < len(clips) else None
        g0, g1 = float(ws[0]["start"]), float(ws[-1]["end"])
        print(
            f"    词级 {g0:8.2f}-{g1:8.2f}  块 "
            + (f"{cl.start:8.2f}-{cl.end:8.2f}" if cl else "     (无)")
            + f"  段 {seg['start']:8.2f}-{seg['end']:8.2f}"
            + (f"  ← 词在块{'外' if cl and (g0 < cl.start or g1 > cl.end) else '内'}")
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
