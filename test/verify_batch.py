#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一批字幕的完整体检：逐字一致 + 结构校验 + 阅读速度 + 漂移自检。

用法：
    python test/verify_batch.py <asr缓存目录> <字幕目录> [--lang ja]

每一支跑四件事：
  1. 逐字一致：字幕文本 vs ASR 原文（去空白后必须完全相同）
  2. 结构校验：调用 tools/validate_srt.py（编号、时间戳、重叠、越界……）
  3. 阅读速度：字/秒分布，超过阈值（日语 13 / 韩语 12 / 英语 22）单独点名
  4. 漂移自检：重新起句处字幕有没有迟到（用 ASR 缓存里的语音区间）
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from analyze_cps import parse as parse_cps  # noqa: E402
from compare_order import compare_one  # noqa: E402

VALIDATE = ROOT / "tools" / "validate_srt.py"

# 各语种的阅读速度上限（字/秒，按去空白后的字符数算）。
# ja=13：项目自定；ko=12：Netflix 韩语字幕规范（韩语单字信息量接近日语）；
# en=22：拉丁文字的宽松上限。
CPS_LIMIT = {"ja": 13.0, "ko": 12.0, "en": 22.0}


class _Cue:
    __slots__ = ("start", "end", "text")

    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text


def drift_of(srt_path: Path, blob: dict) -> dict:
    """用 ASR 缓存里的语音区间做漂移自检。"""
    sys.path.insert(0, str(ROOT / "asr"))
    from timeline import drift_report

    regions = [(float(a), float(b)) for a, b in (blob.get("speech_intervals") or [])]
    cues = []
    ts = re.compile(
        r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})"
    )
    for block in srt_path.read_text(encoding="utf-8-sig").strip().split("\n\n"):
        lines = [x for x in block.split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = ts.search(lines[1])
        if not m:
            continue

        def t(i, m=m):
            h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
            return h * 3600 + mi * 60 + s + ms / 1000

        cues.append(_Cue(t(1), t(5), " ".join(lines[2:])))
    if not cues or not regions:
        return {}
    return drift_report(cues, regions, blob.get("segments"))


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="一批字幕完整体检")
    ap.add_argument("asr_dir")
    ap.add_argument("srt_dir")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "ko"])
    args = ap.parse_args()

    limit = CPS_LIMIT.get(args.lang, 22.0)
    asr_dir = Path(args.asr_dir)
    srt_dir = Path(args.srt_dir)

    index = {}
    for s in srt_dir.rglob("*.srt"):
        index.setdefault(s.name[: -len(".srt")], s)

    rows = []
    for f in sorted(asr_dir.glob("*.asr.json")):
        key = f.name[: -len(".asr.json")]
        srt = index.get(key)
        if srt is None:
            rows.append((key, "缺字幕", "", "", "", ""))
            continue
        blob = json.loads(f.read_text(encoding="utf-8"))

        # 阅读速度阈值按这支自己的语种来（ASR 缓存里记了 language）
        lang = str(blob.get("language") or args.lang).lower()
        limit = CPS_LIMIT.get(lang[:2], 22.0)

        # 1) 逐字一致
        same = compare_one(f, srt)

        # 2) 结构校验
        r = subprocess.run(
            [sys.executable, str(VALIDATE), str(srt)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        v = r.stdout.strip().splitlines()
        vstat = "PASS" if r.returncode == 0 else "FAIL"
        if vstat == "FAIL":
            for line in v:
                if line.startswith(("ERROR", "FAIL", "WARN")):
                    print(f"  [{key}] {line}")

        # 3) 阅读速度
        cues = parse_cps(srt)
        cps = []
        for a, b, txt in cues:
            dur = b - a
            if dur <= 0.01:
                continue
            cps.append((len(txt.replace(" ", "")) / dur, dur, txt))
        cps.sort(key=lambda x: -x[0])
        over = [c for c in cps if c[0] > limit]
        mx = cps[0][0] if cps else 0.0
        med = sorted(c[0] for c in cps)[len(cps) // 2] if cps else 0.0

        # 4) 漂移自检
        rep = drift_of(srt, blob)
        late = len(rep.get("late") or [])
        lag = rep.get("max_lag") or 0.0

        rows.append(
            (
                key,
                "逐字一致" if same else "不一致!!",
                vstat,
                f"{len(cues)}",
                f"max {mx:.1f} / 中位 {med:.1f} / 超标 {len(over)}",
                f"迟到 {late} 处, 最大 {lag:+.2f}s",
            )
        )

    print("\n" + "=" * 100)
    for r in rows:
        print(f"{r[0][:40]:42s} | {r[1]:8s} | {r[2]:4s} | {r[3]:>5s} 条 | {r[4]:34s} | {r[5]}")
    print("=" * 100)
    bad = [r for r in rows if r[1] != "逐字一致" or r[2] != "PASS"]
    print(f"共 {len(rows)} 支；全绿 {len(rows) - len(bad)} 支，问题 {len(bad)} 支")
    for r in bad:
        print(f"  ✗ {r[0][:50]}  逐字={r[1]} 结构={r[2]}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
