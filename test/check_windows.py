#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""离线验算对齐窗口：新策略 vs 旧策略（不占 GPU，只算窗口）。

用法：
    python test/check_windows.py <asr缓存目录>

对每个 <stem>.asr.json：
  * 用新策略（timeline.build_align_windows）建窗；
  * 用旧策略（chars_per_sec 撑窗口）建窗做对照；
  * 统计「窗口吃掉了多少不属于自己那一组的音频」——
    这是把字压成 0.02s、进而做出「50 字/秒」字幕的直接原因。
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "asr"))

from timeline import Clip, build_align_windows, split_words_by_gap  # noqa: E402


def build_groups(segments, clip_of_segment, split_gap=1.0):
    """把段拆成小组，并记下每组的自然时间跨度（= 这一组自己的词时间）。"""
    by_clip: dict[int, list[dict]] = {}
    for idx, seg in enumerate(segments):
        clip = clip_of_segment.get(idx)
        key = id(clip) if clip is not None else -1
        by_clip.setdefault(key, []).append({"seg": idx, "seg_obj": seg})
    out = []
    for key, items in by_clip.items():
        groups = []
        for it in items:
            words = it["seg_obj"].get("words") or []
            if not words:
                continue
            for g in split_words_by_gap(words, split_gap):
                text = "".join((w.get("word") or "") for w in g).strip()
                if not text:
                    continue
                groups.append(
                    {
                        "text": text,
                        "seg": it["seg"],
                        "g0": float(g[0]["start"]),
                        "g1": float(g[-1]["end"]),
                    }
                )
        out.append((items[0]["seg_obj"], groups))
    return out


def build_old_windows(segments, clip_of_segment, chars_per_sec, pad=0.30, split_gap=1.0):
    """旧策略复刻：need = len(text)/chars_per_sec + 0.3，撑不满就往右撑。"""
    by_clip: dict[int, list] = {}
    for idx, seg in enumerate(segments):
        clip = clip_of_segment.get(idx)
        key = id(clip) if clip is not None else -1
        by_clip.setdefault(key, (clip, []))[1].append((idx, seg))
    windows = []
    for clip, items in by_clip.values():
        first_idx = items[0][0]
        last_idx = items[-1][0]
        for idx, seg in items:
            words = seg.get("words") or []
            if not words:
                continue
            groups = split_words_by_gap(words, split_gap)
            for gi, group in enumerate(groups):
                text = "".join((w.get("word") or "") for w in group).strip()
                if not text:
                    continue
                g0 = float(group[0]["start"])
                g1 = float(group[-1]["end"])
                w0 = g0 - pad
                w1 = g1 + pad
                if idx == first_idx and gi == 0 and clip is not None:
                    w0 = clip.start - pad
                if idx == last_idx and gi == len(groups) - 1 and clip is not None:
                    w1 = clip.end + pad
                need = len(text) / max(1.0, chars_per_sec) + 0.3
                if clip is not None:
                    nw0 = max(w0, clip.start)
                    nw1 = min(w1, clip.end)
                    if nw1 - nw0 >= 0.2:
                        w0, w1 = nw0, nw1
                if w1 - w0 < max(0.2, need):
                    w1 = w0 + max(0.2, need)
                windows.append({"text": text, "start": w0, "end": w1, "seg": idx})
    return windows


def foreign_audio(windows, groups):
    """每个窗口吃掉了多少「不属于自己那一组」的音频（秒），取最大/合计。"""
    worst = 0.0
    total = 0.0
    n_bad = 0
    for w, g in zip(windows, groups):
        own0, own1 = g["g0"], g["g1"]
        bad = 0.0
        for other in groups:
            if other is g:
                continue
            o0, o1 = other["g0"], other["g1"]
            if o1 <= w["start"] or o0 >= w["end"]:
                continue
            # 只算落在自己跨度之外的部分
            bad += max(0.0, min(o1, w["end"]) - max(o0, w["start"]))
        if bad > 0.5:
            n_bad += 1
        worst = max(worst, bad)
        total += bad
    return worst, total, n_bad


def main() -> int:
    cache_dir = Path(sys.argv[1])
    lang = sys.argv[2] if len(sys.argv) > 2 else "ja"
    chars_per_sec = 4.0 if lang == "ja" else 13.0

    for blob_path in sorted(cache_dir.glob("*.asr.json")):
        blob = json.loads(blob_path.read_text(encoding="utf-8"))
        segments = blob["segments"]
        clips = [
            Clip(start=float(c["start"]), end=float(c["end"]), regions=[])
            for c in (blob.get("clips") or [])
        ]
        clip_of_segment = {}
        for i, seg in enumerate(segments):
            ci = seg.get("clip")
            if ci is not None and 0 <= ci < len(clips):
                clip_of_segment[i] = clips[ci]

        # 组的自然跨度（按 clip 顺序展平，和 build_align_windows 的顺序一致）
        groups = []
        for _seg_obj, gs in build_groups(segments, clip_of_segment):
            groups.extend(gs)

        new_w = build_align_windows(segments, clip_of_segment, pad=0.30)
        old_w = build_old_windows(segments, clip_of_segment, chars_per_sec)

        nw, ng = len(new_w), len(groups)
        n_old, n_oldg = len(old_w), ng
        print(f"\n=== {blob_path.stem}  (lang={lang}) ===")
        print(f"窗口数：新 {nw} / 旧 {n_old}")

        for label, wins, gs in (("新", new_w, groups[:nw]), ("旧", old_w, groups[:n_oldg])):
            if len(wins) != len(gs):
                print(f"  [{label}] 组数对不上（{len(wins)} vs {len(gs)}），跳过统计")
                continue
            durs = [w["end"] - w["start"] for w in wins]
            worst, total, n_bad = foreign_audio(wins, gs)
            # 窗口内「真实语速」= 字数 / 自己那组的自然时长
            rates = []
            for w, g in zip(wins, gs):
                span = max(0.05, g["g1"] - g["g0"])
                rates.append(len(g["text"]) / span)
            print(
                f"  [{label}] 窗口时长 中位 {statistics.median(durs):6.2f}s "
                f"p90 {sorted(durs)[int(len(durs) * 0.9)]:6.2f}s max {max(durs):6.2f}s"
            )
            print(
                f"  [{label}] 吃掉别人音频：>0.5s 的窗口 {n_bad}/{len(wins)}，"
                f"最多 {worst:.2f}s，合计 {total:.1f}s"
            )
            print(
                f"  [{label}] 自然语速 字/秒 中位 {statistics.median(rates):.1f} "
                f"p90 {sorted(rates)[int(len(rates) * 0.9)]:.1f} max {max(rates):.1f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
