#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""逐字比对：ASR 原文 vs 字幕文本，找出顺序被打乱的位置。

用法：
    python compare_order.py <asr.json> <subtitle.srt>     # 比一支
    python compare_order.py <asr缓存目录> <字幕目录>        # 批量比（缓存里每个 *.asr.json 对应同名 .srt）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})")


def parse_ts(m, i):
    h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
    return h * 3600 + mi * 60 + s + ms / 1000


def read_srt(path: Path):
    cues = []
    for b in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = [x for x in b.split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = TS.search(lines[1])
        if not m:
            continue
        cues.append((parse_ts(m, 1), parse_ts(m, 5), "".join(lines[2:])))
    return cues


def compare_one(asr_path: Path, srt_path: Path) -> bool:
    """比一支。返回 True 表示逐字一致。"""
    blob = json.loads(asr_path.read_text(encoding="utf-8"))
    cues = read_srt(srt_path)
    asr = "".join(s.get("text") or "" for s in blob["segments"])
    srt = "".join(c[2] for c in cues)

    a = re.sub(r"\s", "", asr)
    b = re.sub(r"\s", "", srt)
    if a == b:
        return True

    # 找第一处不一致
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    print(f"\n第一处不一致在第 {i} 字：")
    lo = max(0, i - 40)
    print(f"  ASR  : ...{a[lo:i+40]}")
    print(f"  字幕 : ...{b[lo:i+40]}")

    # 统计所有乱序点
    diffs = []
    j = i
    while j < min(len(a), len(b)) and len(diffs) < 40:
        if a[j] != b[j]:
            diffs.append(j)
            # 往后找 20 字内能重新对齐的位置
            for k in range(j + 1, min(len(a), len(b), j + 20)):
                if a[j:k] == b[j + 1 : k + 1]:
                    j = k
                    break
            else:
                j += 1
        else:
            j += 1
    print(f"\n乱序点 {len(diffs)} 处，前 10 处：")
    for p in diffs[:10]:
        lo = max(0, p - 25)
        print(f"  @{p}")
        print(f"    ASR : ...{a[lo:p+25]}")
        print(f"    字幕 : ...{b[lo:p+25]}")
    return False


def main() -> int:
    p1 = Path(sys.argv[1])
    if p1.is_dir():
        # 批量模式：asr缓存目录 + 字幕目录（字幕可平铺，也可放在各自的子目录里）
        srt_dir = Path(sys.argv[2])
        files = sorted(p1.glob("*.asr.json"))
        # 先建索引：字幕名（不含扩展名） -> 路径
        index = {}
        for s in srt_dir.rglob("*.srt"):
            index.setdefault(s.name[: -len(".srt")], s)
        bad = []
        missing = []
        for f in files:
            key = f.name[: -len(".asr.json")]
            srt = index.get(key)
            if srt is None or not srt.is_file():
                missing.append(key)
                continue
            if not compare_one(f, srt):
                bad.append(f.name[: -len(".asr.json")])
        print(f"\n共 {len(files)} 支，逐字一致 {len(files) - len(bad) - len(missing)} 支")
        if missing:
            print(f"缺字幕 {len(missing)} 支：{missing[:5]}")
        if bad:
            print(f"不一致 {len(bad)} 支：")
            for name in bad:
                print(f"  {name}")
            return 1
        print("全部逐字一致 ✓")
        return 0

    ok = compare_one(p1, Path(sys.argv[2]))
    print("完全一致（去空白后）✓" if ok else "")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
