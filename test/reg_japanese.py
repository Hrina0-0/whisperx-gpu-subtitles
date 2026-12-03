#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""日语/中文链路的排版回归：拿旧的 atoms 缓存重跑一次字幕排版。

改动 subtitle_writer 的排版逻辑后，用同一份 atoms 重新生成字幕，跟旧的
subtitle.srt 对比：

  * 文字必须一字不差（排版改动不能动内容）
  * 不能出现重叠
  * 顺便看时长有没有变得更合理

纯 CPU，不碰 GPU。

用法：python reg_japanese.py [测试目录 ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "asr"))

from subtitle_writer import Atom, build_cues, fmt_ts  # noqa: E402

TS = __import__("re").compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def sec(t: str) -> float:
    h, mi, s, ms = TS.match(t.strip()).groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000


def load_atoms(path: Path) -> list[Atom]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Atom(
            text=d["text"],
            start=float(d["start"]),
            end=float(d["end"]),
            punct=bool(d.get("punct")),
            latin=bool(d.get("latin")),
        )
        for d in data
    ]


def load_srt(path: Path):
    raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    cues = []
    for block in raw.strip().split("\n\n"):
        lines = [l for l in block.split("\n") if l.strip()]
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        a, b = lines[1].split(" --> ")
        cues.append((sec(a), sec(b), "\n".join(lines[2:])))
    return cues


def main() -> int:
    dirs = [Path(p) for p in sys.argv[1:]] or [
        HERE / "new_dtm",
        HERE / "new_vocaloid",
        HERE / "fix_chinese",
    ]
    bad = 0
    for d in dirs:
        atoms_p, asr_p, srt_p = d / "atoms.json", d / "asr.json", d / "subtitle.srt"
        if not (atoms_p.is_file() and srt_p.is_file()):
            print(f"[skip] {d.name}：缺 atoms.json/subtitle.srt")
            continue
        speech = None
        if asr_p.is_file():
            blob = json.loads(asr_p.read_text(encoding="utf-8"))
            speech = [(float(a), float(b)) for a, b in blob.get("speech_intervals", [])]

        atoms = load_atoms(atoms_p)
        cues = build_cues(
            atoms, max_width=25, max_count=1, max_cps=12.0, speech=speech
        )
        new = [(c.start, c.end, c.text) for c in cues]
        old = load_srt(srt_p)

        same_text = [t for _, _, t in old] == [t for _, _, t in new]
        overlap = sum(max(0.0, new[i][1] - new[i + 1][0]) for i in range(len(new) - 1))
        old_min = min((b - a for a, b, _ in old), default=0)
        new_min = min((b - a for a, b, _ in new), default=0)
        old_short = sum(1 for a, b, _ in old if b - a < 0.8)
        new_short = sum(1 for a, b, _ in new if b - a < 0.8)
        start_shift = max(
            (abs(o[0] - n[0]) for o, n in zip(old, new)), default=0.0
        )
        status = "OK" if same_text and overlap <= 0.001 else "FAIL"
        if status == "FAIL":
            bad += 1
        print(
            f"[{status}] {d.name}: {len(old)} -> {len(new)} 条 | 文字一致 {same_text} | "
            f"重叠 {overlap:.3f}s | 起点最大变动 {start_shift:.3f}s | "
            f"最短时长 {old_min:.2f}->{new_min:.2f} | <0.8s {old_short}->{new_short}"
        )
        if not same_text:
            for i, (o, n) in enumerate(zip(old, new)):
                if o[2] != n[2]:
                    print(f"    第 {i+1} 条不同：旧 {o[2]!r} / 新 {n[2]!r}")
                    break
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
