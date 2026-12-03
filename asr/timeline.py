#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
时间轴：VAD 语音区间 → 识别块 → 对齐窗口 → 对齐后吸附 → 漂移自检。

## 为什么要有这个模块

「对齐器在长静音后的重新起句处会漂移」这个问题的根源是：**识别块（ASR clip）
的边界不是落在真实发声点上**。

强制对齐器（wav2vec2 CTC）有两个结构性缺陷：

1. **它把窗口里的第一个词钉在窗口起点**，没法把窗口内部的长静音表达出来；
2. 窗口一旦包含了长静音，窗口里静音之后的那段文字就会被拉到静音之前
   （实测某段 7 秒静音，faster-whisper 把静音后面的词标到了静音前 8.7 秒处）。

所以只要**识别块跨过了一段长静音**，块内「重新起句」那一段的起算点就必然是错的。

本模块的做法：**整条时间轴只认 VAD 的语音区间**。

* 识别块在「静音 >= split_gap」处断开，块的起点 = 某段语音的起点；
  → 重新起句永远是一个块的起点，块内不再有长静音。
* 对齐窗口两端锚定到 VAD 的语音区间（不是 faster-whisper 的词级时间戳），
  → 窗口一定包住真实发声，强制对齐不会在错位的音频上强行排字。
* 对齐之后把落在语音区间外的字吸附回最近的边界，作为最后一道保险。
* 最后跑一次漂移自检：把成片字幕和语音区间对照，滞后/超前直接报出来。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Clip:
    """一个识别块（一次 ASR 解码的音频窗口）。"""

    start: float
    end: float
    regions: list[tuple[float, float]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


# ------------------------------------------------------------------ VAD


def run_vad(audio, vad, onset: float = 0.5, offset: float = 0.363) -> list[tuple[float, float]]:
    """跑 VAD，返回排序后的语音区间 [(起, 止), ...]。

    ``vad`` 是 vad.py 的后端对象（有 ``segments()``）；也兼容 whisperx 原生的
    ``Silero`` 对象。
    """
    if hasattr(vad, "segments"):
        return vad.segments(audio)
    waveform = vad.preprocess_audio(audio)
    segs = vad({"waveform": waveform, "sample_rate": 16000})
    return sorted((float(s.start), float(s.end)) for s in segs)


# ------------------------------------------------------------------ 识别块


def filter_regions(
    regions: list[tuple[float, float]], min_duration: float = 0.8
) -> tuple[list[tuple[float, float]], int]:
    """丢掉太短的语音区间（换气、咂嘴、伴奏引起的误报）。

    这些碎片单独拿去解码很危险：Whisper 被迫在 0.5 秒的非语音上编字，
    实测在 DTM 教程里连续幻觉出两句「さようなら。」。

    返回 (过滤后的区间, 丢掉的段数)。
    """
    if min_duration <= 0:
        return list(regions), 0
    kept = [r for r in regions if (r[1] - r[0]) >= min_duration]
    return kept, len(regions) - len(kept)


def build_clips(
    regions: list[tuple[float, float]],
    max_len: float = 28.0,
    split_gap: float = 0.8,
) -> tuple[list[Clip], list[str]]:
    """把语音区间切成识别块。

    规则（按顺序）：
      1. 相邻区间之间有 >= ``split_gap`` 秒的静音 → 断开，各成一块。
         **这一条是修漂移的关键**：重新起句之后必然是一块的新起点。
      2. 一块的长度超过 ``max_len`` → 也断开（ASR 单次解码不超过 30 秒）。
      3. 单个语音区间本身超过 ``max_len``（罕见）→ 按比例切开，并记一条警告。

    返回 (识别块列表, 警告列表)。
    """
    warnings: list[str] = []
    if not regions:
        return [], warnings

    groups: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    for r in regions:
        if cur:
            gap = r[0] - cur[-1][1]
            span = r[1] - cur[0][0]
            if gap >= split_gap or span > max_len:
                groups.append(cur)
                cur = []
        cur.append(r)
    if cur:
        groups.append(cur)

    clips: list[Clip] = []
    for g in groups:
        start, end = g[0][0], g[-1][1]
        if end - start <= max_len:
            clips.append(Clip(start=start, end=end, regions=list(g)))
            continue
        # 单块太长：在内部最大的间隙处切开
        gaps = [
            (g[i + 1][0] - g[i][1], i)
            for i in range(len(g) - 1)
        ]
        gaps.sort(reverse=True)
        if gaps and gaps[0][0] >= 0.3:
            cut = gaps[0][1] + 1
            for part in (g[:cut], g[cut:]):
                if part:
                    clips.append(
                        Clip(start=part[0][0], end=part[-1][1], regions=list(part))
                    )
            warnings.append(
                f"有一块语音长达 {end - start:.1f}s，已在内部 {gaps[0][0]:.2f}s 的间隙处切开"
            )
        else:
            n = max(2, int((end - start) / max_len) + 1)
            step = (end - start) / n
            for k in range(n):
                a = start + k * step
                b = start + (k + 1) * step
                sub = [r for r in g if r[1] > a and r[0] < b]
                clips.append(Clip(start=a, end=b, regions=sub))
            warnings.append(
                f"有一块语音长达 {end - start:.1f}s 且内部没有明显间隙，只能按比例切开"
                "（这段的起句点可能有零点几秒误差）"
            )
    return clips, warnings


# ------------------------------------------------------------------ 对齐窗口

# wav2vec2 的特征是 20ms 一帧 → 50 帧/秒。一帧最多排一个字，
# 留点余量：每个字至少 1.3 帧。
ALIGN_FRAME_RATE = 50.0
MIN_FRAMES_PER_CHAR = 1.3

# 相邻窗口之间允许的音频重叠（秒）。只留一点点，
# 免得两个窗口各自把对方的字排歪。
WINDOW_OVERLAP_TOL = 0.05

# 识别块（VAD 的一整段）的发声点，最多只许比这一组自己的起点早这么多。
#
# 以前窗口的起点是无条件锚到块首的（w0 = min(w0, clip.start)），
# 于是只要 VAD 把一段响亮的演示音乐/伴奏误判成语音，
# 窗口就会往前伸进去一大截，强制对齐便锁到那段音乐上——
# 整句话被提前一两秒，字幕落到没有语音的地方
# （韩语《SPAGHETTI》教程实测：VAD 区间 183.3-185.7 是低音演示，
#   真正的说话在 185.9-188.0，字幕却排到了 183.3）。
# 现在只容许小幅提前，超出这个额度就按这一组自己的时间定窗口。
CLIP_ANCHOR_TOL = 0.5


def split_words_by_gap(words: list[dict], gap: float) -> list[list[dict]]:
    """按词间空档把一段切成若干小组（每组内部没有超过 gap 的停顿）。"""
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and float(w["start"]) - float(cur[-1]["end"]) >= gap:
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def _overlapping_regions(
    a: float, b: float, regions: list[tuple[float, float]], tol: float
) -> list[tuple[float, float]]:
    return [r for r in regions if r[1] > a - tol and r[0] < b + tol]


def _nearest_region(t: float, regions: list[tuple[float, float]]) -> tuple[float, float] | None:
    if not regions:
        return None
    best = None
    best_d = None
    for r in regions:
        d = 0.0 if r[0] <= t <= r[1] else min(abs(t - r[0]), abs(t - r[1]))
        if best_d is None or d < best_d:
            best, best_d = r, d
    return best


def build_align_windows(
    segments: list[dict],
    clip_of_segment: dict[int, Clip],
    pad: float = 0.30,
    split_gap: float = 1.0,
) -> list[dict]:
    """给每个 ASR 段生成对齐窗口。

    窗口的原则：**按这一组自己的词时间定，不要按「每秒几个字」撑**。

    以前用「字数 ÷ 语速」兜底窗口长度（日语 4 字/秒），可真实日语是
    7~10 字/秒，于是窗口被撑长 2~3 倍，把下一个窗口的语音也吞了进来
    —— 相邻窗口在错位的音频上排字，字被压成 0.02s，
    一条字幕就变成「50 字/秒」（★全3一支实测 62 字/秒）。

    现在：

    1. 窗口 = 这一组自己的词时间 ± pad；
    2. 识别块的第一组起点锚到 VAD 发声点，末组终点锚到块的末尾
       （但只容许提前/超出 0.5s：VAD 把演示音乐当语音时，
         窗口伸进去，字就排到音乐上，整句提前 —— 见 CLIP_ANCHOR_TOL）；
    3. 相邻窗口不许吃掉彼此的音频（最多重叠 0.05s）；
    4. 窗口下限按**帧率**算（wav2vec2 一帧 20ms，一个字至少 1.3 帧），
       保证字排得下，而不是靠语速假设。
    """
    # 按识别块把段分组
    by_clip: dict[int, tuple[Clip | None, list[tuple[int, dict]]]] = {}
    for idx, seg in enumerate(segments):
        clip = clip_of_segment.get(idx)
        key = id(clip) if clip is not None else -1
        by_clip.setdefault(key, (clip, []))[1].append((idx, seg))

    windows: list[dict] = []
    for clip, items in by_clip.values():
        # 先把这个块里的所有小组收齐（含各自的自然时间跨度 g0/g1）
        groups: list[dict] = []
        for idx, seg in items:
            words = seg.get("words") or []
            if not words:
                continue
            for group in split_words_by_gap(words, split_gap):
                text = "".join((w.get("word") or "") for w in group).strip()
                if not text:
                    continue
                groups.append(
                    {
                        "text": text,
                        "seg": idx,
                        "g0": float(group[0]["start"]),
                        "g1": float(group[-1]["end"]),
                    }
                )

        n = len(groups)
        for gi, g in enumerate(groups):
            w0 = g["g0"] - pad
            w1 = g["g1"] + pad
            # 块内第一组 → 起点锚到块的 VAD 发声点
            # （只容许提前 CLIP_ANCHOR_TOL：再多就是 VAD 把非语音当成了语音）
            if gi == 0 and clip is not None and clip.start >= w0 - CLIP_ANCHOR_TOL:
                w0 = min(w0, clip.start)
            # 块内最后一组 → 终点延伸到块的末尾（同理，只容许小幅超出）
            if gi == n - 1 and clip is not None and clip.end <= w1 + CLIP_ANCHOR_TOL:
                w1 = max(w1, clip.end)
            # 不许吃掉邻居的音频
            if gi > 0:
                w0 = max(w0, groups[gi - 1]["g1"] - WINDOW_OVERLAP_TOL)
            if gi < n - 1:
                w1 = min(w1, groups[gi + 1]["g0"] + WINDOW_OVERLAP_TOL)
            # 钳到识别块内（块里没有长静音，对齐才准）
            if clip is not None:
                w0 = max(w0, clip.start)
                w1 = min(w1, clip.end)
            # 窗口至少要装得下这些字：按帧率算下限，不按语速猜
            need = len(g["text"]) / ALIGN_FRAME_RATE * MIN_FRAMES_PER_CHAR
            if w1 - w0 < need:
                # 先往右撑，撑到邻居的边界为止
                if gi < n - 1:
                    limit = groups[gi + 1]["g0"] + WINDOW_OVERLAP_TOL
                    w1 += min(need - (w1 - w0), max(0.0, limit - w1))
                # 右边没地方了 → 往左撑
                if w1 - w0 < need and gi > 0:
                    floor = groups[gi - 1]["g1"] - WINDOW_OVERLAP_TOL
                    w0 -= min(need - (w1 - w0), max(0.0, w0 - floor))
                # 还是不够 → 硬撑（极端情况，宁可窗口长一点也别把字丢掉）
                if w1 - w0 < need:
                    w1 = w0 + need
            windows.append(
                {
                    "text": g["text"],
                    "start": w0,
                    "end": w1,
                    "seg": g["seg"],
                    # 这一组自己的时间跨度：ASR 给的锚点。
                    # 对齐结果要跟它对得上，对不上就说明排到别的声音上去了。
                    "g0": g["g0"],
                    "g1": g["g1"],
                }
            )
    return windows


# ------------------------------------------------------------------ 对齐后吸附


def snap_to_speech(
    words: list[dict],
    regions: list[tuple[float, float]],
    tol: float = 0.35,
) -> dict:
    """把落在语音区间之外的词吸回最近的语音边界。

    这是最后一道保险：正常情况下对齐结果本来就落在语音区间里，
    一旦有偏差（窗口错位、强制对齐在静音上排字），这里能把它拉回来。
    """
    stats = {"snapped": 0, "max_shift": 0.0}
    if not regions:
        return stats
    for w in words:
        s, e = float(w["start"]), float(w["end"])
        if _overlapping_regions(s - tol, e + tol, regions, 0.0):
            continue
        # 不在任何语音区间里 → 吸到最近的那一段
        best = None
        best_d = None
        for a, b in regions:
            if s < a:
                d = a - s
                # 落在区间之前 → 吸到区间起点。
                # 结束时间必须落在起点之后：直接取 min(e, a+0.2) 会在 e < a 时
                # 造出 end < start 的非法区间。
                target = (a, max(a + 0.05, min(e, a + 0.2)))
            else:
                d = s - b
                # 落在区间之后 → 吸到区间终点附近，但要**保留词自己的时长**。
                # 直接用 (max(s-0.2, b), b) 会把结束时间拽到起点之前，
                # 造出 end < start 的非法区间（实测 61 个字被吸成了
                # 238.97 -> 237.10 这种脏数据）。
                ns = max(s - 0.2, b)
                target = (ns, ns + max(0.05, e - s))
            if best_d is None or d < best_d:
                best, best_d = target, d
        if best is None:
            continue
        shift = abs(best[0] - s)
        w["start"], w["end"] = best
        stats["snapped"] += 1
        stats["max_shift"] = max(stats["max_shift"], shift)

    # 兜底：任何词的结束时间都必须晚于开始时间。
    # 非法区间会让后面的断句和排序全乱（实测出现过 61 个）。
    for w in words:
        s, e = w.get("start"), w.get("end")
        if s is None or e is None:
            continue
        if e <= s:
            w["end"] = float(s) + 0.05
    return stats


# ------------------------------------------------------------------ 漂移自检


def drift_report(
    cues: list,
    regions: list[tuple[float, float]],
    segments: list[dict] | None = None,
    min_gap: float = 1.0,
    late_tol: float = 0.8,
) -> dict:
    """拿成片字幕和语音区间对照，检查「重新起句处字幕是不是迟到了」。

    要分清两种完全不同的毛病：

    * **漂移（late）**：识别模型确实在这一段识别出了内容，
      但字幕的时间戳落在后面 —— 这就是本项目要治的病。
    * **没识别出来（missing）**：识别结果里这一段本来就是空的
      （多半是伴奏/演示音乐被 VAD 当成了语音，模型转不出来）。
      这不是时间轴的错，调时间轴也治不好。

    所以传入 ``segments``（ASR 原始段）才能把两者分开；
    不传就一律按漂移算。

    返回 {"restarts": [...], "late": [...], "missing": [...], "max_lag": float, ...}
    """
    report = {
        "restarts": [],
        "late": [],
        "missing": [],
        "outside": [],
        "max_lag": 0.0,
        "n_cues": len(cues),
    }
    if not cues or not regions:
        return report

    def _covers(items, t, get_s, get_e):
        return any(get_s(x) <= t + 0.05 and get_e(x) > t for x in items)

    # 1) 每个「长静音之后的重新起句」：字幕应该在那里就出现
    for i in range(len(regions) - 1):
        gap = regions[i + 1][0] - regions[i][1]
        if gap < min_gap:
            continue
        T = regions[i + 1][0]

        # 有字幕直接盖住这个起句点 → 没毛病
        cover = next(
            (c for c in cues if c.start <= T + 0.05 and c.end > T),
            None,
        )
        if cover is not None:
            report["restarts"].append(
                {"t": T, "gap": gap, "lag": 0.0, "status": "ok", "text": cover.text}
            )
            continue

        # 起句点之后最近的一条字幕
        nxt = next((c for c in cues if c.start > T), None)
        if nxt is None:
            report["restarts"].append(
                {"t": T, "gap": gap, "lag": None, "status": "missing", "text": ""}
            )
            report["missing"].append(report["restarts"][-1])
            continue

        lag = nxt.start - T
        # 识别结果里这一段是空的吗？空 → 不是时间轴的锅
        if segments is not None and not _covers(
            segments, T, lambda s: float(s["start"]), lambda s: float(s["end"])
        ):
            report["restarts"].append(
                {"t": T, "gap": gap, "lag": lag, "status": "missing", "text": nxt.text}
            )
            report["missing"].append(report["restarts"][-1])
            continue

        status = "late" if lag > late_tol else "ok"
        report["restarts"].append(
            {"t": T, "gap": gap, "lag": lag, "status": status, "text": nxt.text}
        )
        if status == "late":
            report["late"].append(report["restarts"][-1])
            report["max_lag"] = max(report["max_lag"], lag)

    # 2) 所有落在「静音里」的字幕起点（应该很少）
    for c in cues:
        if not _overlapping_regions(c.start, c.end, regions, 0.05):
            report["outside"].append(c)
    return report
