#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""重新起句滞后测量：找出每个「长静音之后的重新起句」点，检查字幕什么时候才出现。

判据（不依赖 faster-whisper 的时间戳，它在长静音处本身就不可靠）：
  * 用 silero VAD 的语音区间当作发声区间的客观参照；
  * 对每个「静音 >= min_gap 的间隔」，取它后面的第一个语音起点 = 重新起句时刻 T；
  * 找到第一条**覆盖 T 之后**的字幕 cue，看它的起点比 T 晚了多少秒；
  * 同时列出 T 前后字幕的字，看看是不是「说了好几句字幕才冒出来」。

用法：
    .\\.venv\\Scripts\\python.exe test\\measure_restart_lag.py test\\baseline_vocaloid

退出码（2025-12 起不再永远是 0）：
    0 = 没有「滞后超过 1 秒」的重新起句点；1 = 有；2 = 文件读不了。
    「识别不出内容」的起句点不计入滞后统计（伴奏被当成语音，不是时间轴的问题）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})")

# 滞后的硬红线（秒）
LAG_LIMIT = 1.0


def parse_ts(m, i):
    h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
    return h * 3600 + mi * 60 + s + ms / 1000


def read_srt(path: Path):
    cues = []
    blocks = path.read_text(encoding="utf-8").strip().split("\n\n")
    for b in blocks:
        lines = [x for x in b.strip().split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = TS.search(lines[1])
        if not m:
            continue
        cues.append((parse_ts(m, 1), parse_ts(m, 5), " ".join(lines[2:])))
    return cues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--min-gap", type=float, default=1.0)
    ap.add_argument("--asr", default="asr.json", help="ASR 结果文件名（默认 asr.json）")
    ap.add_argument("--srt", default="subtitle.srt", help="字幕文件名（默认 subtitle.srt）")
    ap.add_argument("--json", action="store_true", help="多打一行 [json] {...}")
    args = ap.parse_args()

    d = Path(args.dir)
    try:
        blob = json.loads((d / args.asr).read_text(encoding="utf-8"))
        cues = read_srt(d / args.srt)
    except (OSError, ValueError) as exc:
        print(f"[lag] 读不了 {d / args.asr} 或 {d / args.srt}：{exc}", file=sys.stderr)
        return 2
    iv = sorted((float(a), float(b)) for a, b in blob["speech_intervals"])
    segs = blob.get("segments") or []

    print(f"[lag] 语音区间 {len(iv)} 段，字幕 {len(cues)} 条")
    print(f"[lag] 字幕覆盖 {cues[0][0]:.2f} -> {cues[-1][1]:.2f}")

    restarts = []
    for i in range(len(iv) - 1):
        gap = iv[i + 1][0] - iv[i][1]
        if gap >= args.min_gap:
            restarts.append((iv[i][1], iv[i + 1][0], gap, iv[i + 1][0]))

    print(f"\n[lag] 重新起句点 {len(restarts)} 处（静音 >= {args.min_gap}s）")
    print(f"{'静音区间':>22} {'静音':>7} {'起句T':>9} {'字幕起点':>9} {'滞后':>7}  首条字幕")
    lags = []
    missing = []
    for gs, ge, gap, T in restarts:
        # 有字幕盖住起句点 → 没毛病
        cover = next((c for c in cues if c[0] <= T + 0.05 and c[1] > T), None)
        if cover is not None:
            print(f"{gs:9.2f}->{ge:9.2f} {gap:6.2f}s {T:9.2f} {cover[0]:9.2f} {0.0:+7.2f}  {cover[2][:26]}")
            continue
        cand = next((c for c in cues if c[0] > T), None)
        if cand is None:
            print(f"{gs:9.2f}->{ge:9.2f} {gap:6.2f}s {T:9.2f} {'(无字幕)':>9}")
            missing.append((T, gap, None))
            continue
        lag = cand[0] - T
        # 识别结果里这一段是空的吗？空 → 不是时间轴的锅
        seg = next((s for s in segs if s["start"] <= T + 0.05 and s["end"] > T), None)
        if seg is None:
            missing.append((T, gap, lag))
            print(f"{gs:9.2f}->{ge:9.2f} {gap:6.2f}s {T:9.2f} {cand[0]:9.2f} {lag:+7.2f}  "
                  f"[识别为空] {cand[2][:26]}")
            continue
        lags.append((lag, gap, T, cand[2]))
        print(f"{gs:9.2f}->{ge:9.2f} {gap:6.2f}s {T:9.2f} {cand[0]:9.2f} {lag:+7.2f}  {cand[2][:26]}")

    if lags:
        print(f"\n[lag] 滞后 中位 {sorted(x[0] for x in lags)[len(lags) // 2]:+.2f}s  "
              f"最大 {max(x[0] for x in lags):+.2f}s")
        print(f"[lag] 滞后 > 1s 的起句点：{sum(1 for x in lags if x[0] > 1)}/{len(restarts)}")
        print(f"[lag] 滞后 > 2s 的起句点：{sum(1 for x in lags if x[0] > 2)}/{len(restarts)}")

        # 相关性：静音越长，滞后越大吗？
        print("\n[lag] 静音长度 vs 滞后")
        for lag, gap, T, txt in sorted(lags, key=lambda x: -x[1])[:8]:
            print(f"   静音 {gap:6.2f}s -> 滞后 {lag:+6.2f}s  (T={T:.2f})  {txt[:24]}")
    if missing:
        print(f"\n[lag] 另有 {len(missing)} 处重新起句**识别不出内容**"
              "（伴奏/演示音乐被当成语音，不是时间轴的问题）")

    over = sum(1 for x in lags if x[0] > LAG_LIMIT)
    if over:
        print(f"[lag] 体检结论：有红线未通过（{over} 处重新起句滞后超过 {LAG_LIMIT:.0f} 秒）")
    else:
        print("[lag] 体检结论：通过")

    if args.json:
        print("[json] " + json.dumps({
            "intervals": len(iv),
            "cues": len(cues),
            "restarts": len(restarts),
            "lag_median": (sorted(x[0] for x in lags)[len(lags) // 2] if lags else None),
            "lag_max": (max(x[0] for x in lags) if lags else None),
            "lag_over_1s": over,
            "lag_over_2s": sum(1 for x in lags if x[0] > 2),
            "empty_restarts": len(missing),
            "ok": over == 0,
        }, ensure_ascii=False))
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
