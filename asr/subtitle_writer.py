#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
字幕断句与输出。

只做两件事：
  1. 把「词级时间戳」排成一条条字幕（按停顿 / 标点 / 字数 / 时长断句）；
  2. 写成 srt / vtt / txt / tsv。

相比旧版去掉了：
  * 音频能量兜底（build_voiced_mask 等）—— 有背景音乐时能量法把 74% 的时间
    都算成「有声」，根本分不出静音，而且 VAD 区间本来就一直都在，不需要它；
  * 「前一条结束太晚就把后一条开始往后推」的连锁放大：现在改成
    **裁短前一条**，而不是把后一条推后——推后会让误差一路累积下去。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# ------------------------------------------------------------------ 字符集

# 日文/中文常用标点（长音符「ー」是假名，不算标点）
_PUNCT_SET = (
    "、。，．・：；？！…‥「」『』（）【】〔〕｛｝［］＜＞＝＋－＊／＼＆％＄＃＠"
    "～〜’”“”"
    ",.!?;:()[]{}<>@$%&*+=_|/\\"
)
PUNCT_RE = re.compile("^[" + re.escape(_PUNCT_SET) + "\\s]+$")
PUNCT_CHARS = set(_PUNCT_SET)

# 单独成词的拉丁字母/数字（用来把 Cubase 合成一个整体）
LATIN_CHAR_RE = re.compile(r"^[0-9A-Za-z]$")

# 完整的拉丁词（按空格分词的语言里，一个词就是一个整体，不能再跟邻居合并）
# 词尾可以带逗号等次级标点（drums, / 17.3），这样它还算一个「拉丁词」，
# 不会被当成日语那种独立标点单元。
LATIN_WORD_RE = re.compile(r"^\s*[0-9A-Za-z][0-9A-Za-z'’\-\.,!?:;]*$")

# 词尾的句读号：可以作为断句点（英文里句号/问号/叹号后面才能换行）
TAIL_PUNCT_RE = re.compile(r"[.!?…]['\"’”)\]]*$")

# 字幕的最大「字/秒」。日语正常朗读约 6~8 字/秒，超过就来不及读。
MAX_CPS = 12.0

# 统计计数器（供 transcribe.py 读取并打印）
_STATS: dict[str, int] = {}


# ------------------------------------------------------------------ 数据结构


@dataclass
class Atom:
    """最小排版单元：一个字符，或一整串拉丁字母/数字。"""

    text: str
    start: float
    end: float
    punct: bool = False
    latin: bool = False


@dataclass
class Cue:
    start: float
    end: float
    text: str
    atoms: list[Atom] = field(default_factory=list)


# ------------------------------------------------------------------ 排版单元


def build_atoms(result: dict) -> list[Atom]:
    """把词级结果整理成排版单元：连续的拉丁/数字合并成一个不可分割的整体。

    英语这类「按空格分词」的语言，对齐器会在每个词上标 ``sp``（前面有空格）。
    这时：
      * 词与词之间要把空格补回去，否则会拼成 ``Okayguys,we'reback.``；
      * 每个词本身就是完整的，**不能**跟邻居合并成拉丁长串
        （``I`` 和 ``going`` 是两个词，不是一个词组）。
    日语的词里没有 ``sp``，走的还是原来那条「单字拉丁合并」的路径。
    日语原文里的空格由对齐器挂在词前面传下来（``" C"``），
    所以这里按「去掉空格后的部分」判断是不是拉丁字符，文本本身保留空格；
    行首/行尾的空格在排版（``_wrap``）时会去掉。
    """
    atoms: list[Atom] = []
    seg_no = 0
    for seg in result.get("segments", []):
        seg_no += 1
        first_in_seg = True
        for w in seg.get("words") or []:
            text = w.get("word")
            if not text:
                continue
            s = float(w.get("start", 0.0))
            e = float(w.get("end", 0.0))
            if text.strip() == "":
                if atoms and atoms[-1].latin:
                    atoms[-1].latin = False
                continue
            if "sp" in w:
                # 完整的词：前面有空格就补上；词尾句读号作为断句点
                sp = bool(w.get("sp"))
                if first_in_seg and seg_no > 1:
                    # 识别段之间也是词边界（上一段结尾和这一段开头之间有空格）
                    sp = True
                full = (" " if sp else "") + text
                atoms.append(
                    Atom(
                        text=full,
                        start=s,
                        end=e,
                        punct=bool(TAIL_PUNCT_RE.search(full)),
                        latin=bool(LATIN_WORD_RE.match(full)),
                    )
                )
                first_in_seg = False
                continue
            # 日语路径的词可能带前导空格（对齐时从原文保留下来，见 aligner._chars_to_words）：
            # 判断是不是拉丁字符要看**去掉空格**的部分，但文本要保留空格，
            # 否则 CIRCUS PANIC!!! 会被粘成 CIRCUSPANIC!!!。
            core = text.lstrip()
            if LATIN_CHAR_RE.match(core):
                if atoms and atoms[-1].latin:
                    atoms[-1].text += text
                    atoms[-1].end = max(atoms[-1].end, e)
                    continue
                atoms.append(Atom(text=text, start=s, end=e, punct=False, latin=True))
                continue
            atoms.append(
                Atom(text=text, start=s, end=e, punct=bool(PUNCT_RE.match(text)), latin=False)
            )
    return atoms


def build_atoms_from_segments(segments: list[dict]) -> list[Atom]:
    """没有词级对齐时（--no-align），退化成「一段一个排版单元」。

    这样至少能出一份时间轴大致正确的字幕，而不是空文件。
    """
    atoms: list[Atom] = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        atoms.append(
            Atom(
                text=text,
                start=float(seg.get("start", 0.0)),
                end=float(seg.get("end", 0.0)),
                punct=False,
                latin=False,
            )
        )
    return atoms


# ------------------------------------------------------------------ 断句


def _find_punct_break(atoms: list[Atom], lo: int, hi: int, lookback: int) -> int:
    """在 [lo, hi) 里从后往前找最近的标点单元，返回下标，找不到返回 -1。"""
    k = hi - 1
    for _ in range(lookback):
        if k < lo:
            return -1
        if atoms[k].punct:
            return k
        k -= 1
    return -1


def _atom_text(a: Atom, highlight: bool) -> str:
    return f"<u>{a.text}</u>" if highlight else a.text


def _punct_line_cut(cand: list[Atom], max_width: int, tail_extra: int) -> int:
    """在一段候选文字里找最合适的断句点：带句读号的拉丁词。

    英文的「词」之间没有空格可以断，但句号/问号/叹号才是断句点。
    返回要切到第几个原子（切点之后的词挪到下一行），找不到返回 0。

    cand     —— 已经排进第一行的原子 + 第一个放不下的原子
    tail_extra —— cand 之后还没排版的总长度（算进下一行的长度）
    """
    total = sum(len(a.text) for a in cand)
    for k in range(len(cand) - 1, 0, -1):
        if not (cand[k].punct and cand[k].latin):
            continue
        head = sum(len(a.text) for a in cand[: k + 1])
        tail = total - head + tail_extra
        if head > max_width:
            continue
        # 第一行不能太短，剩下的一段也不能太长（否则下一行会溢出）
        if head < max_width * 0.35 or tail > max_width:
            continue
        return k + 1
    return 0


def _wrap(atoms: list[Atom], max_width: int, max_count: int, highlight: bool = False) -> list[str]:
    """把一条 cue 的内容排成 1~max_count 行，每行不超过 max_width 个字符。

    宁可最后一行超长，也不丢字。

    行首/行尾的空格会去掉（英文的词间空格是记在词上的，行首那个要去掉）。
    英文优先在句号/问号/叹号之后断行，而不是硬生生切在宽度上。
    """
    if max_count <= 1:
        return ["".join(_atom_text(a, highlight) for a in atoms).strip()]

    n = len(atoms)
    # suffix_len[i] = 从第 i 个原子开始的剩余总长度
    suffix_len = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix_len[i] = suffix_len[i + 1] + len(atoms[i].text)

    lines: list[str] = []
    i = 0
    while i < n:
        # 先按宽度排，看看第一个放不下的是哪个原子
        j = i
        cur_len = 0
        while j < n and (j == i or cur_len + len(atoms[j].text) <= max_width):
            cur_len += len(atoms[j].text)
            j += 1
        if j >= n or len(lines) >= max_count - 1:
            # 最后一行：剩下的全部排进去（宁可超长也不丢字）
            lines.append("".join(_atom_text(a, highlight) for a in atoms[i:]).strip())
            break
        cand = atoms[i : j + 1]
        cut = _punct_line_cut(cand, max_width, suffix_len[j + 1])
        if cut:
            lines.append("".join(_atom_text(a, highlight) for a in cand[:cut]).strip())
            i += cut
        else:
            lines.append("".join(_atom_text(a, highlight) for a in cand[:-1]).strip())
            i = j
    return [ln.strip() for ln in lines] or [""]


def _range_len(atoms: list[Atom], lo: int, hi: int) -> int:
    return sum(len(atoms[k].text) for k in range(lo, hi))


def _body_len(text: str) -> int:
    """正文长度：末尾的标点不计入（惯例上标点不占行宽）。"""
    s = text.rstrip().replace("\n", "")
    while s and s[-1] in PUNCT_CHARS:
        s = s[:-1]
    return len(s)


# 汉字（含中日韩统一表意文字）——用来避免在词中间断句
_KANJI_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def _is_kanji(ch: str) -> bool:
    return bool(ch) and bool(_KANJI_RE.match(ch))


def _split_word_kanji(atoms: list[Atom], idx: int) -> bool:
    """atoms[idx-1] 与 atoms[idx] 之间是不是把一个词从中间切开了。

    典型例子：把「動画」切成「動」+「画で」。汉字之间切开基本都是切坏了词。
    """
    if idx <= 0 or idx >= len(atoms):
        return False
    a, b = atoms[idx - 1], atoms[idx]
    if a.punct or b.punct:
        return False
    ta, tb = a.text, b.text
    if not ta or not tb:
        return False
    return _is_kanji(ta[-1]) and _is_kanji(tb[0])


def build_cues(
    atoms: list[Atom],
    max_width: int = 25,
    max_count: int = 1,
    max_seconds: float = 7.0,
    max_gap: float = 1.2,
    punct_lookback: int = 6,
    min_duration: float = 0.20,
    highlight: bool = False,
    short_chars: int = 8,
    target_min: int = 12,
    max_cps: float = MAX_CPS,
    speech: list[tuple[float, float]] | None = None,
    max_fill_gap: float = 3.0,
    min_read: float = 0.8,
) -> list[Cue]:
    """按字数/时长/停顿切分成字幕条目。

    断句优先级：停顿 > 标点 > 硬性字数上限。
    拉丁词作为整体不会被截断（build_atoms 已经合并）。
    min_read：一条字幕至少显示这么久（秒），否则一闪而过根本读不到。
    """
    max_width = max(1, int(max_width))
    max_total = max_width * max(1, int(max_count))

    # ---- 0) 超长原子强制拆分（ASR 幻觉出几百字的重复串时兜底）----
    if any(_body_len(a.text) > max_total for a in atoms):
        new_atoms: list[Atom] = []
        for a in atoms:
            if _body_len(a.text) <= max_total:
                new_atoms.append(a)
                continue
            pieces = [a.text[k : k + max_width] for k in range(0, len(a.text), max_width)]
            span = (a.end - a.start) / len(pieces)
            for k, piece in enumerate(pieces):
                new_atoms.append(
                    Atom(
                        text=piece,
                        start=a.start + k * span,
                        end=a.start + (k + 1) * span,
                        punct=False,
                        latin=a.latin,
                    )
                )
        atoms = new_atoms

    # ---- 1) 先算出每条的 atom 区间 ----
    ranges: list[list[int]] = []
    n = len(atoms)
    i = 0
    while i < n:
        j = i
        buf = ""
        while j < n:
            a = atoms[j]
            if j > i:
                if a.start - atoms[j - 1].end > max_gap:
                    break
                if _body_len(buf + a.text) > max_total:
                    break
                if a.end - atoms[i].start > max_seconds:
                    break
            buf += a.text
            j += 1

        if j > i + 1:
            # 有溢出：尽量回退到靠后的标点处断句
            k = _find_punct_break(atoms, i, j, punct_lookback)
            if k > i and _range_len(atoms, i, k + 1) >= 8:
                j = k + 1
            # 避免把汉字词从中间切开
            if j < n and _split_word_kanji(atoms, j):
                for back in range(1, 9):
                    k2 = j - back
                    if k2 <= i:
                        break
                    if not _split_word_kanji(atoms, k2):
                        j = k2
                        break

        ranges.append([i, j])
        i = j

    # ---- 2) 纯标点的条目并入上一条 ----
    kept: list[list[int]] = []
    pending: list[int] | None = None
    for lo, hi in ranges:
        text = "".join(atoms[k].text for k in range(lo, hi)).strip()
        if text and all(ch in PUNCT_CHARS for ch in text):
            if kept:
                kept[-1][1] = hi
            else:
                pending = [lo, hi]
            continue
        if pending is not None:
            lo = pending[0]
            pending = None
        kept.append([lo, hi])
    if pending is not None and kept:
        kept[-1][1] = pending[1]

    # ---- 3) 过短的条目：与前一条重新分配字符 ----
    keep_ratio = 0.6
    k = 1
    while k < len(kept):
        lo, hi = kept[k]
        cur_len = _range_len(atoms, lo, hi)
        plo, phi = kept[k - 1]
        prev_len = _range_len(atoms, plo, phi)
        if cur_len < short_chars and prev_len > max_total * keep_ratio:
            total = prev_len + cur_len
            keep_prev = max(1, int(max_total * keep_ratio))
            want_cur = max(target_min, min(max_total, total - keep_prev))
            move = want_cur - cur_len
            if move > 0:
                moved = 0
                new_phi = phi
                while new_phi > plo + 1 and moved < move:
                    if atoms[new_phi - 1].punct:
                        break
                    new_phi -= 1
                    moved += len(atoms[new_phi].text)
                if moved > 0:
                    kept[k - 1][1] = new_phi
                    kept[k][0] = new_phi
                    if kept[k][1] <= kept[k][0]:
                        kept[k][1] = kept[k][0] + 1
        k += 1

    # ---- 3b) 碎片合并：太短的条目并入相邻条目 ----
    merged = True
    while merged:
        merged = False
        for k in range(len(kept)):
            lo, hi = kept[k]
            cur_len = _range_len(atoms, lo, hi)
            if cur_len > short_chars:
                continue
            if k > 0:
                plo, phi = kept[k - 1]
                gap = atoms[lo].start - atoms[phi - 1].end
                span = atoms[hi - 1].end - atoms[plo].start
                if (
                    _range_len(atoms, plo, phi) + cur_len <= max_total
                    and gap <= max_gap
                    and span <= max_seconds
                ):
                    kept[k - 1][1] = hi
                    kept.pop(k)
                    merged = True
                    break
            if k + 1 < len(kept):
                nlo, nhi = kept[k + 1]
                gap = atoms[nlo].start - atoms[hi - 1].end
                span = atoms[nhi - 1].end - atoms[lo].start
                if (
                    cur_len + _range_len(atoms, nlo, nhi) <= max_total
                    and gap <= max_gap
                    and span <= max_seconds
                ):
                    kept[k + 1][0] = lo
                    kept.pop(k)
                    merged = True
                    break

    # ---- 3c) 跨静音的碎片归并（按日语黏着规则决定并入哪一侧）----
    _PARTICLE = set("はがをにてでもやのへからねよさぞかな")
    frag_max = 2

    def _frag_dir(text: str) -> str:
        t = text.strip()
        if not t:
            return "prev"
        if t[0] in _PARTICLE:
            return "next"
        if _is_kanji(t[0]):
            return "next"
        return "prev"

    def _merge_ok(a: int, b: int) -> bool:
        """把 kept[b] 并入 kept[a]（a 在前），成功返回 True。"""
        alo, ahi = kept[a]
        blo, bhi = kept[b]
        merged_text = "".join(atoms[x].text for x in range(alo, bhi))
        if _body_len(merged_text) > max_total:
            return False
        if atoms[bhi - 1].end - atoms[alo].start > max_seconds * 1.2:
            return False
        kept[a][1] = bhi
        kept.pop(b)
        return True

    changed = True
    while changed:
        changed = False
        for k in range(len(kept)):
            lo, hi = kept[k]
            cur_text = "".join(atoms[x].text for x in range(lo, hi))
            if len(cur_text) > frag_max:
                continue
            d = _frag_dir(cur_text)
            order = [("prev", k - 1), ("next", k + 1)] if d == "prev" else [("next", k + 1), ("prev", k - 1)]
            for kind, j in order:
                if kind == "prev":
                    if j < 0 or j >= len(kept) or j + 1 != k:
                        continue
                    if _merge_ok(j, k):
                        changed = True
                        break
                else:
                    if j < 0 or j >= len(kept) or j != k + 1:
                        continue
                    if _merge_ok(k, j):
                        changed = True
                        break
            if changed:
                break

    # ---- 4) 生成 Cue ----
    cues: list[Cue] = []
    for lo, hi in kept:
        seg = atoms[lo:hi]
        if not seg:
            continue
        lines = _wrap(seg, max_width, max_count, highlight)
        cues.append(
            Cue(
                start=seg[0].start,
                end=seg[-1].end,
                text="\n".join(lines),
                atoms=seg,
            )
        )

    # ---- 5) 不重叠：裁短前一条，而不是把后一条往后推 ----
    # 旧版是「后一条 start = 前一条 end」，一旦前一条 end 偏大，误差会一路
    # 累积，越往后字幕越晚——这正是「字幕比语音晚好几秒」的放大机制。
    for idx in range(len(cues) - 1):
        a, b = cues[idx], cues[idx + 1]
        if b.start < a.end:
            a.end = max(a.start + 0.05, b.start)
    for c in cues:
        if c.end <= c.start:
            c.end = c.start + min_duration

    # ---- 5b) 兜底：不允许任何一条挂太久 ----
    hard_cap = max_seconds + 1.0
    if any(c.end - c.start > hard_cap for c in cues):
        out: list[Cue] = []
        for c in cues:
            seg = c.atoms
            if len(seg) < 2 or (c.end - c.start) <= hard_cap:
                out.append(c)
                continue
            mid = (c.start + c.end) / 2
            cut = None
            for k in range(1, len(seg)):
                if seg[k].start >= mid:
                    break
                cut = k
            if cut is None:
                out.append(c)
                continue
            left, right = seg[:cut], seg[cut:]
            out.append(
                Cue(
                    start=left[0].start,
                    end=left[-1].end,
                    text="".join(_atom_text(a, highlight) for a in left).strip(),
                    atoms=left,
                )
            )
            out.append(
                Cue(
                    start=right[0].start,
                    end=right[-1].end,
                    text="".join(_atom_text(a, highlight) for a in right).strip(),
                    atoms=right,
                )
            )
        cues = out

    # ---- 6) 安全网：修掉「闪一下」的条目（字/秒超过 max_cps / 显示时间太短）----
    # 上限只能到下一条字幕开始之前：宁可这条偏快，也不能让两条同时显示。
    # 注意 limit 的初值必须是「下一条开始」，不是 c.end —— 否则 limit > c.end
    # 永远不成立，这段延长逻辑等于死代码，「Let's see.」0.19 秒那种一闪而过的
    # 字幕就会留在成品里。
    for idx, c in enumerate(cues):
        body = _body_len(c.text)
        if body <= 0:
            continue
        # 既要跟得上阅读速度，也要够人看清（太短的内容光闪现根本读不到）
        need = max(body / max_cps, min_read)
        have = c.end - c.start
        if have >= need:
            continue
        deficit = need - have
        if idx + 1 < len(cues):
            limit = max(c.start + 0.05, cues[idx + 1].start - 0.04)
        else:
            limit = c.end + deficit
        if limit > c.end:
            c.end = min(c.end + deficit, limit)

    # ---- 7) 说话时字幕不要断档 ----
    # 相邻两段各自在自己的音频窗口里对齐，段尾/段首会各留一段空白。
    # 两段之间如果正好落在 VAD 判定的连续语音里，拼起来就是
    # 「人还在说话，字幕突然没了」的空洞 —— 把前一条延到后一条开始即可。
    filled = 0
    if speech:
        for idx in range(len(cues) - 1):
            a, b = cues[idx], cues[idx + 1]
            gap = b.start - a.end
            if gap <= 0.15 or gap > max_fill_gap:
                continue
            covered = 0.0
            for x, y in speech:
                lo, hi = max(a.end, x), min(b.start, y)
                if hi > lo:
                    covered += hi - lo
            if covered / gap >= 0.6:
                a.end = min(b.start, a.start + max_seconds + 1.5)
                filled += 1
    if filled:
        _STATS["filled_gaps"] = _STATS.get("filled_gaps", 0) + filled
    return cues


# ------------------------------------------------------------------ 输出


def fmt_ts(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_ts_vtt(seconds: float) -> str:
    return fmt_ts(seconds).replace(",", ".")


def write_srt(cues: list[Cue], path) -> Path:
    out = []
    for i, c in enumerate(cues, 1):
        out.append(str(i))
        out.append(f"{fmt_ts(c.start)} --> {fmt_ts(c.end)}")
        out.append(c.text)
        out.append("")
    p = Path(path)
    p.write_text("\n".join(out), encoding="utf-8")
    return p


def write_vtt(cues: list[Cue], path) -> Path:
    out = ["WEBVTT", ""]
    for c in cues:
        out.append(f"{fmt_ts_vtt(c.start)} --> {fmt_ts_vtt(c.end)}")
        out.append(c.text)
        out.append("")
    p = Path(path)
    p.write_text("\n".join(out), encoding="utf-8")
    return p


def write_txt(cues: list[Cue], path) -> Path:
    p = Path(path)
    p.write_text("\n".join(c.text for c in cues) + "\n", encoding="utf-8")
    return p


def write_tsv(cues: list[Cue], path) -> Path:
    out = []
    for c in cues:
        out.append(f"{fmt_ts(c.start).replace(',', '.')} --> {fmt_ts(c.end).replace(',', '.')}\t{c.text}")
    p = Path(path)
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
    return p
