#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
词级强制对齐（wav2vec2 CTC），批量实现。

为什么自己写而不用 whisperx.align()：
  1. whisperx.align() 在**每个 segment 的循环里**都重新加载一次 NLTK 的 punkt
     分句器（whisperx/alignment.py:192 `nltk_load(f'tokenizers/punkt_tab/...')`）。
     实测 83 段的对齐里，光这一项就吃掉 19.6 秒（占 57%）——它每次都要重新
     解析 punkt 的 tab 文件（170 万次 readline）。而日语/中文根本不需要
     punkt 分句（whisperx 的 PUNKT_LANGUAGES 里没有 ja/zh）。
  2. 它逐段做一次 GPU 前向，没有任何批量化。
  3. 它在热路径上反复建 pandas DataFrame / groupby / interpolate。

实测（670 秒音频 / 83 段）：34.4 秒 → 3 秒以内。

对齐算法本身是 torchaudio 强制对齐教程的 CTC trellis，
这里用 numpy 重写（trellis 只用到 blank 列和 token 列，内存和速度都更好）。
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import numpy as np

# 调试钩子：设 WHISPERX_ALIGN_DEBUG=<json 路径> 后，把对齐结果排序前后的
# 词序落盘，用来查「字幕字符乱序」这类问题。正常跑不启用。
_DEBUG_DUMP = os.environ.get("WHISPERX_ALIGN_DEBUG", "")

# 没有空格的语言：逐字成词
LANGUAGES_WITHOUT_SPACES = {"ja", "zh", "yue", "th", "lo", "my", "km", "bo"}

# 对齐结果允许偏离「这一组自己的时间」多少（秒）。
#
# 这一组自己的时间是 ASR 给的锚点，也就是「这段话大概在哪」的答案。
# 排出来的字如果整体偏出锚点这么多，说明强制对齐锁到了别的声音上
# （最常见：VAD 把响亮的演示音乐当成了语音，对齐窗口伸了进去，
#  字就排到音乐上去了 —— 韩语《SPAGHETTI》教程 3:04 就是这么偏了 1.7 秒）。
# 偏出去就拉回锚点，宁可粗一点也不让字幕落到没有语音的地方。
ALIGN_ANCHOR_TOL = 0.8


# ------------------------------------------------------------------ 模型加载


def resolve_align_model_dir(lang: str, project_root: Path, explicit: str | None = None) -> Path | None:
    """找出该语言的对齐模型目录。

    查找顺序：
      1. 命令行显式指定的 ``--align-model-dir``；
      2. 项目内 ``models/align/<lang>``（用户自己放好的离线模型）；
      3. 项目内 ``models/<模型名>``，模型名取自 HuggingFace 上该语言的默认模型
         （日语是 ``models/wav2vec2-large-xlsr-53-japanese``）；
      4. None → 交给 HuggingFace 自动下载（需要联网）。

    原来的实现**不管什么语言都套同一个日语模型**，所以中文/英语素材的
    词级对齐是纯错的（日语 wav2vec2 的词表里没有「视/频/编/讲/调/插/效」等
    简体字，这些字会退化成通配符，对齐结果没有意义）。
    """
    if explicit:
        p = Path(explicit).expanduser()
        return p if p.is_dir() else None

    names = []
    hf_name = DEFAULT_ALIGN_MODEL_NAMES.get(lang)
    if hf_name:
        names.append(hf_name.split("/")[-1])

    candidates = [project_root / "models" / "align" / lang]
    candidates += [project_root / "models" / n for n in names]
    candidates += [project_root / "models" / f"wav2vec2-large-xlsr-53-{lang}"]
    for cand in candidates:
        if (cand / "config.json").exists():
            return cand
    return None


# 各语言默认使用的 HF 模型（whisperx 的 DEFAULT_ALIGN_MODELS_HF 精简版）
DEFAULT_ALIGN_MODEL_NAMES = {
    "ja": "jonatasgrosman/wav2vec2-large-xlsr-53-japanese",
    "zh": "jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn",
    "yue": "jonatasgrosman/wav2vec2-large-xlsr-53-yue-chinese-hk",
    "en": "WAV2VEC2_ASR_BASE_960H",
    "de": "VOXPOPULI_ASR_BASE_10K_DE",
    "fr": "VOXPOPULI_ASR_BASE_10K_FR",
    "es": "VOXPOPULI_ASR_BASE_10K_ES",
    "it": "VOXPOPULI_ASR_BASE_10K_IT",
    "nl": "jonatasgrosman/wav2vec2-large-xlsr-53-dutch",
    "uk": "Yehor/wav2vec2-xls-r-300m-uk-with-small-lm",
    "ru": "jonatasgrosman/wav2vec2-large-xlsr-53-russian",
    "pl": "jonatasgrosman/wav2vec2-large-xlsr-53-polish",
    "ar": "jonatasgrosman/wav2vec2-large-xlsr-53-arabic",
    "fi": "jonatasgrosman/wav2vec2-large-xlsr-53-finnish",
    "pt": "jonatasgrosman/wav2vec2-large-xlsr-53-portuguese",
    "tr": "mpoyraz/wav2vec2-xls-r-300m-cv7-turkish",
    "da": "saattrupdan/wav2vec2-xls-r-300m-ftspeech",
    "he": "imvladikon/wav2vec2-xls-r-300m-hebrew",
    "vi": "nguyenvulebinh/wav2vec2-base-vi-vlsp2020",
    "ko": "kresnik/wav2vec2-large-xlsr-korean",
    "cs": "comodoro/wav2vec2-xls-r-300m-cs-250",
    "hu": "comodoro/wav2vec2-xls-r-300m-hu",
    "ro": "gigant/romanian-wav2vec2",
    "el": "jonatasgrosman/wav2vec2-large-xlsr-53-greek",
}


def load_align_model(lang: str, device: str, model_dir: Path | None = None):
    """加载对齐模型，返回 (model, metadata)。metadata 里有词表和 blank id。"""
    import time

    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    if model_dir is not None:
        name_or_path = str(model_dir)
        local_only = True
    else:
        name_or_path = DEFAULT_ALIGN_MODEL_NAMES.get(lang)
        if name_or_path is None:
            raise ValueError(
                f"没有 {lang} 的默认对齐模型，请用 --align-model-dir 指定本地模型目录"
                f"（目录里要有 config.json / model.safetensors / vocab.json）"
            )
        local_only = False

    t0 = time.time()
    processor = Wav2Vec2Processor.from_pretrained(name_or_path, local_files_only=local_only)
    t1 = time.time()
    model = Wav2Vec2ForCTC.from_pretrained(name_or_path, local_files_only=local_only)
    t2 = time.time()
    model = model.to(device).eval()
    if str(device).startswith("cuda"):
        torch.cuda.synchronize()
        # 记下「模型权重已经占住」的基线：之后清缓存的判断按「比基线多涨多少」来算，
        # 跟显卡型号、模型大小无关。
        _release_base[0] = torch.cuda.memory_reserved() // (1024 * 1024)
    t3 = time.time()

    vocab = processor.tokenizer.get_vocab()
    metadata = {
        "language": lang,
        "dictionary": {c.lower(): code for c, code in vocab.items()},
        "vocab_size": len(vocab),
        # HF 的 Wav2Vec2ForCTC 用 config.pad_token_id 作为 CTC blank
        "blank_id": int(model.config.pad_token_id)
        if model.config.pad_token_id is not None
        else 0,
        "sample_rate": 16000,
        # 加载耗时拆开：读盘 / 反序列化 / 搬上显卡，三者慢的原因完全不同
        "load_timings": {
            "processor": t1 - t0,
            "from_pretrained": t2 - t1,
            "to_device": t3 - t2,
        },
    }
    return model, metadata


# ------------------------------------------------------------------ CTC 对齐


def _clean_char(text: str, dictionary: dict) -> tuple[list[str], list[int]]:
    """挑出能在词表里找到的字符，并记录它们在原文里的下标。

    找不到的字符（数字、符号、外文）保留下来当通配符 —— 和 whisperx 一致。
    """
    clean_char: list[str] = []
    clean_cdx: list[int] = []
    for cdx, char in enumerate(text):
        c = char.lower()
        if c in dictionary:
            clean_char.append(c)
            clean_cdx.append(cdx)
        elif c not in (" ", "|"):
            clean_char.append(c)
            clean_cdx.append(cdx)
    return clean_char, clean_cdx


def _force_align(emission: np.ndarray, tokens: list[int], blank_id: int):
    """CTC 强制对齐：返回 {token_index: (start_frame, end_frame)}。

    emission: (T, V) 的 log-softmax 概率；tokens: 每个位置对应的词表 id。
    算法来自 torchaudio 的 forced alignment 教程（trellis + 回溯 + 合并重复）。
    """
    T = emission.shape[0]
    N = len(tokens)
    if N == 0 or T < 2:
        return None

    e_blank = emission[:, blank_id]
    e_tok = emission[:, tokens]  # (T, N)

    trellis = np.full((T + 1, N + 1), -np.inf, dtype=np.float32)
    trellis[0, 0] = 0.0
    np.cumsum(e_blank, out=trellis[1:, 0])
    trellis[0, -N:] = -np.inf
    # 这两行必须和 whisperx 逐字一致（注意是 [-N:] 不是 [T-N:]）：
    # 差一行会让最后 N 帧整片变成 inf，回溯的决策跟着全错，
    # 结果就是所有字都被挤到窗口末尾（实测整段字幕晚了 4.3 秒）。
    trellis[-N:, 0] = np.inf

    for t in range(T):
        trellis[t + 1, 1:] = np.maximum(
            trellis[t, 1:] + e_blank[t],
            trellis[t, :-1] + e_tok[t],
        )

    # ---- 回溯 ----
    j = N
    t_start = int(np.argmax(trellis[:, j]))
    # path 里存 (token_index, time_index)
    path: list[tuple[int, int]] = []
    for t in range(t_start, 0, -1):
        stayed = trellis[t - 1, j] + e_blank[t - 1]
        changed = trellis[t - 1, j - 1] + e_tok[t - 1, j - 1]
        path.append((j - 1, t - 1))
        if changed > stayed:
            j -= 1
            if j == 0:
                break
    path.reverse()

    # ---- 合并重复：同一个 token 的连续帧合成一段 ----
    spans: dict[int, list[int]] = {}
    i = 0
    while i < len(path):
        k = i
        while k + 1 < len(path) and path[k + 1][0] == path[i][0]:
            k += 1
        spans[path[i][0]] = [path[i][1], path[k][1] + 1]
        i = k + 1
    return spans


def _valid_frames(n_samples: int, feat_extract_norm: str = "group") -> int:
    """wav2vec2 卷积堆栈输出的帧数。

    group 归一化：kernel=400, stride=320 → (L-400)//320 + 1
    layer 归一化：只做一次 stride=320 的卷积 → L // 320
    """
    if n_samples < 400:
        return 1
    if feat_extract_norm == "layer":
        return max(1, n_samples // 320)
    return max(1, (n_samples - 400) // 320 + 1)


_RELEASE_EVERY = 8
_release_counter = [0]

# 模型上卡之后，允许缓存块比基线多涨多少（MiB）。超过就立刻把缓存块还给驱动。
#
# 为什么不能只按窗口数清：对齐窗口长度各不相同 → 每种长度都会在 PyTorch 的
# caching allocator 里留一块显存，而且只涨不跌。实测一支 25 分钟视频的对齐阶段，
# 整卡峰值能到 6GB（8GB 的卡只剩 2GB 余量，再长一点的视频就会触发 WDDM 换页，
# 前向从 0.03 秒变成 200 秒以上，整批卡死）。
#
# 旧写法是「每 8 个窗口清一次」，清得太晚：这一轮刚好攒够 8 种尺寸的缓存块
# 才清，峰值已经冲上去了（实测整卡峰值 6,102 MiB）。改成看真实占用，
# 超过「基线 + 余量」就清，峰值被按住（实测降到 2,998 MiB，产物逐字节相同，
# 对齐耗时 23.9 秒 → 21.0 秒）。
#
# 用相对基线而不是绝对值：wav2vec2-large 的权重本身就占约 1.3GB reserved，
# 绝对阈值在不同显卡/模型上含义完全不同。
_RELEASE_HEADROOM_MIB = int(os.environ.get("WHISPERX_ALIGN_HEADROOM_MIB", "300"))
_release_base = [0]


def _release_cache() -> None:
    """把显存缓存块还给驱动（占用超阈值时立刻清，否则每 ``_RELEASE_EVERY`` 个窗口清一次）。

    对齐窗口长度各不相同 → PyTorch 的 caching allocator 会为每种尺寸各留一块
    显存，而且只涨不跌。几十个 30 秒的长窗口就能把 8GB 显存占满（实测
    reserved 涨到 7.8GB），之后 WDDM 开始把显存换页到内存，GPU 前向从
    0.03 秒变成 200 秒以上，整批卡死。定期清缓存，显存占用才稳得住。
    """
    import torch

    if not torch.cuda.is_available():
        return
    _release_counter[0] += 1
    over = False
    if _release_base[0]:
        # 只有在 GPU 上跑、并且已经记下基线时才用阈值判断
        # （基线是 0 说明这次没走 GPU，用旧的按窗口数清更保险）。
        try:
            reserved_mib = torch.cuda.memory_reserved() // (1024 * 1024)
            over = (reserved_mib - _release_base[0]) > _RELEASE_HEADROOM_MIB
        except Exception:  # noqa: BLE001 - 取不到占用就按老规矩走
            over = False
    if not over and _release_counter[0] % _RELEASE_EVERY:
        return
    try:
        torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 - 清缓存失败不该影响对齐
        pass


def _batch_emissions(
    model,
    audios: list[np.ndarray],
    device: str,
    max_batch: int,
    max_samples: int,
    throttle=None,
):
    """批量跑 wav2vec2，返回 [(emission_numpy, valid_frames), ...]（与输入同序）。

    批次大小受两个上限约束：
      * ``max_batch`` 个窗口；
      * ``max_samples`` 个采样点（= 一批里音频的总秒数 × 16000）。

    第二个上限很重要：wav2vec2-large 的注意力是 O(T²)，8 个 30 秒窗口一次
    前向会吃掉 7~8 GB 显存（8GB 显存的卡会被直接撑爆），
    机器会卡到没反应。所以这里按**总音频长度**分批，而不是按个数。

    **但 ``max_batch`` 默认给 1**，因为批量前向在本机会踩到 cuDNN 的形状病态
    （实测：同一条 2.14 秒音频，单条前向 0.03 秒，4 条一批 18 秒，慢 650 倍；
    8 条 10 秒一批比 4 条慢 30 倍）。单条反而最快，GPU 也不会被占满。

    真的还是不够（显存被别的程序占着）就自动把这一批拆成两半重试，
    并把后续批次的总秒数上限砍半 —— 不砍的话，几百个窗口每批都 OOM 一次，
    光重试就能拖掉十几分钟。

    ``throttle`` 是可调用对象 throttle(耗时秒数)：每批跑完调用一次，
    用来把 GPU 占空率压到指定比例（不传就是不限速）。

    每处理几个窗口就把显存缓存块还给驱动（见 ``_release_cache``）：
    窗口长度各不相同 → caching allocator 会为每种尺寸各留一块显存，只涨不跌，
    几十个长窗口就能把 8GB 显存占满，之后 WDDM 开始换页，前向会从 0.03 秒
    变成 200 秒以上（实测整批卡死）。
    """
    norm = getattr(model.config, "feat_extract_norm", "group")
    order = sorted(range(len(audios)), key=lambda i: len(audios[i]))

    results: list[tuple[np.ndarray, int] | None] = [None] * len(audios)

    cap = [max(1, int(max_samples))]
    floor = max(8000, int(max_samples) // 16)
    oom = [0]

    def run(idx_list: list[int]):
        batch = [audios[k] for k in idx_list]
        max_len = max(len(a) for a in batch)
        t0 = time.time()
        try:
            emission = _forward(model, batch, max_len, device)
        except Exception as exc:
            msg = str(exc).lower()
            if "out of memory" not in msg or len(batch) == 1:
                raise
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            oom[0] += 1
            if oom[0] <= 4:
                cap[0] = max(cap[0] // 2, floor)
                print(
                    f"[align] 显存不够，这一批（{len(batch)} 个窗口）拆成两半重试；"
                    f"后续批次总秒数上限降到 {cap[0] / 16000:.1f}s"
                )
            half = len(idx_list) // 2
            run(idx_list[:half])
            run(idx_list[half:])
            return
        if throttle is not None:
            throttle(time.time() - t0)
        for k, a in enumerate(batch):
            valid = min(emission.shape[1], _valid_frames(len(a), norm))
            results[idx_list[k]] = (emission[k, :valid], len(a))
        _release_cache()

    i = 0
    while i < len(order):
        batch_idx = [order[i]]
        total = len(audios[order[i]])
        j = i + 1
        while (
            j < len(order)
            and len(batch_idx) < max_batch
            and total + len(audios[order[j]]) <= cap[0]
        ):
            batch_idx.append(order[j])
            total += len(audios[order[j]])
            j += 1
        i = j
        run(batch_idx)

    return [r for r in results if r is not None]


def _forward(model, batch: list[np.ndarray], max_len: int, device: str) -> np.ndarray:
    """一次前向，返回 (batch, frames, vocab) 的 log-softmax。"""
    import torch

    values = np.zeros((len(batch), max_len), dtype=np.float32)
    mask = np.zeros((len(batch), max_len), dtype=np.int64)
    for k, a in enumerate(batch):
        values[k, : len(a)] = a
        mask[k, : len(a)] = 1
    with torch.inference_mode():
        logits = model(
            torch.from_numpy(values).to(device),
            attention_mask=torch.from_numpy(mask).to(device),
        ).logits
        emission = torch.log_softmax(logits, dim=-1)
    return emission.float().cpu().numpy()


def align_windows(
    windows: list[dict],
    model,
    metadata: dict,
    audio: np.ndarray,
    device: str = "cuda",
    batch_size: int = 1,
    max_batch_seconds: float = 16.0,
    sr: int = 16000,
    stats: list | None = None,
    throttle=None,
) -> list[dict]:
    """把若干「文本 + 音频窗口」强制对齐成词级时间戳。

    windows: [{"text": str, "start": float, "end": float}, ...]
    返回:   [{"word": str, "start": float, "end": float}, ...]（按文本顺序）

    ``stats`` 非空时，会往里塞每个窗口的统计（字数/帧数/对上几个字），
    用来排查「字幕缺点字」。

    ``throttle`` 是可调用对象 throttle(耗时秒数)，每批 GPU 前向结束后调用，
    用来限制 GPU 占空率。
    """
    if not windows:
        return []

    dictionary = metadata["dictionary"]
    blank_id = metadata["blank_id"]
    lang = metadata["language"]
    no_space = lang in LANGUAGES_WITHOUT_SPACES

    # ---- 准备每个窗口的文本与音频 ----
    prepared = []
    for w in windows:
        text = (w.get("text") or "").strip()
        if not text:
            continue
        clean_char, clean_cdx = _clean_char(text, dictionary)
        if not clean_char:
            continue
        f1 = max(0, int(w["start"] * sr))
        f2 = min(len(audio), int(w["end"] * sr))
        if f2 - f1 < 400:
            f2 = min(len(audio), f1 + 400)
        if f2 - f1 < 32:
            continue
        prepared.append(
            {
                "text": text,
                "clean_char": clean_char,
                "clean_cdx": clean_cdx,
                "audio": audio[f1:f2],
                # 时间轴必须和真正送进模型的音频对得上。
                # 窗口伸到音频末尾之外时，如果还用窗口的原始终点，
                # 「帧 → 秒」的换算会被放大好几倍（实测整段偏移 4 秒）。
                "t1": f1 / sr,
                "t2": f2 / sr,
                "seg": w.get("seg"),
                # 这一组自己的时间跨度（锚点）：对齐结果要跟它对得上
                "g0": w.get("g0"),
                "g1": w.get("g1"),
            }
        )
    if not prepared:
        return []

    # ---- 批量前向 ----
    emissions = _batch_emissions(
        model,
        [p["audio"] for p in prepared],
        device,
        max(1, int(batch_size)),
        int(max_batch_seconds * sr),
        throttle=throttle,
    )

    # ---- 逐窗口求解 trellis ----
    out: list[dict] = []
    n_reanchored = 0
    first_seg = prepared[0].get("seg")
    for wi, (p, (emission, _n)) in enumerate(zip(prepared, emissions)):
        text_clean = p["clean_char"]
        dictionary_ids = []
        wildcard_id = None
        unknown = [c for c in text_clean if c not in dictionary]
        if unknown:
            # 通配符列 = 除 blank 外所有类别的最大概率
            non_blank = np.ones(emission.shape[1], dtype=bool)
            non_blank[blank_id] = False
            wildcard = emission[:, non_blank].max(axis=1)
            emission = np.concatenate([emission, wildcard[:, None]], axis=1)
            wildcard_id = emission.shape[1] - 1
        for c in text_clean:
            dictionary_ids.append(dictionary.get(c, wildcard_id))

        spans = _force_align(emission, dictionary_ids, blank_id)
        if stats is not None:
            stats.append(
                {
                    "start": p["t1"],
                    "end": p["t2"],
                    "chars": len(text_clean),
                    "frames": int(emission.shape[0]),
                    "spans": 0 if spans is None else len(spans),
                    "audio": len(p["audio"]),
                    "text": p["text"][:30],
                }
            )
        if spans is None:
            continue

        # 帧 → 秒
        t1, t2 = p["t1"], p["t2"]
        n_frames = emission.shape[0]
        ratio = (t2 - t1) / max(1, n_frames - 1)

        # 字符级时间
        char_time: dict[int, tuple[float, float]] = {}
        for pos, cdx in enumerate(p["clean_cdx"]):
            span = spans.get(pos)
            if span is None:
                continue
            char_time[cdx] = (t1 + span[0] * ratio, t1 + span[1] * ratio)

        # 拼成词
        words = _chars_to_words(p["text"], char_time, no_space)
        if words and not no_space:
            # 段与段之间也是词边界：上一段最后一个词和这一段第一个词之间有空格。
            # _chars_to_words 只看得到本段文本，看不到段外，所以在这里补上
            # （否则字幕会变成 “channels.So I'm going to show you both”）。
            seg_id = p.get("seg")
            if seg_id is not None and seg_id != first_seg:
                words[0]["sp"] = True
        # ---- 对齐结果的合理性检查 ----
        # 这一组自己的时间（ASR 给的锚点）就是「这段话大概在哪」的答案。
        # 排出来的字整体偏出锚点太远 → 强制对齐锁到了别的声音上，
        # 这时把时间拉回锚点，别让字幕落到没有语音的地方。
        if words and p.get("g0") is not None and p.get("g1") is not None:
            a0, a1 = float(p["g0"]), float(p["g1"])
            s0, s1 = float(words[0]["start"]), float(words[-1]["end"])
            if s0 < a0 - ALIGN_ANCHOR_TOL or s1 > a1 + ALIGN_ANCHOR_TOL:
                _rescale_to_span(words, a0, a1)
                n_reanchored += 1
                if stats is not None:
                    stats.append(
                        {
                            "reanchored": True,
                            "start": s0,
                            "end": s1,
                            "anchor": (a0, a1),
                            "text": p["text"][:30],
                        }
                    )
        for k, w in enumerate(words):
            w["seg"] = p["seg"]
            if _DEBUG_DUMP:
                # 全局递增的原始序号：排序后拿它比对，就能看出顺序有没有被时间戳带偏。
                w["_ord"] = len(out) + k
                w["_win"] = wi
        out.extend(words)

    # 文本顺序是权威的，这里**不能**按时间戳重排。
    # 对齐窗口之间会有一点重叠（0.05s 余量），后一个窗口的首字
    # 可能比前一个窗口的末字还早 —— 那是时间戳估歪了，不是顺序错了。
    # 以前按时间重排，结果把标点换到了后面的字前面（实测日语 59 处，
    # 全是各窗口末尾的「、。」，和后一个窗口的首字只差 1 帧）。
    n_fixed = _fix_word_overlaps(out)
    if _DEBUG_DUMP:
        _dump_debug(out, prepared, n_fixed)
    if n_reanchored:
        print(
            f"[align] {n_reanchored} 组的对齐结果偏出了自己的时间锚点"
            f"（多半是窗口伸进了非语音的演示音乐），已拉回锚点"
        )
    return out


def _rescale_to_span(words: list[dict], a0: float, a1: float) -> None:
    """把一组词的时间整体缩放回锚点区间（内部相对比例保持不变）。

    用在「强制对齐排到别的声音上」之后：宁可粗一点，
    也不能让字幕出现在没有语音的地方。
    """
    s0 = float(words[0]["start"])
    s1 = float(words[-1]["end"])
    if s1 - s0 <= 1e-6:
        # 退化情况（所有字挤在同一点）：按数量均分
        n = max(1, len(words))
        step = (a1 - a0) / n
        for i, w in enumerate(words):
            w["start"] = a0 + step * i
            w["end"] = w["start"] + step
        return
    k = (a1 - a0) / (s1 - s0)
    for w in words:
        w["start"] = a0 + (float(w["start"]) - s0) * k
        w["end"] = a0 + (float(w["end"]) - s0) * k


_MIN_DUR = 0.02


def _fix_word_overlaps(words: list[dict]) -> int:
    """修掉相邻词的时间重叠 —— 文本顺序一个字都不动。

    时间戳只是估计值：相邻词只要不重叠，字幕的分行和时长就都对。

    **硬要求：不压缩时长。** 以前修重叠时把后一个字压成 0.02s，
    一串 20 多个字就变成「50 字/秒」（1/0.02），字幕根本没法看
    （★全3一支实测最高 62 字/秒）。现在只做三件事：

    1. 前一个字挪得动 → 整体前移（保住它自己的时长）；
    2. 挪不动 → 后一个字整体往后推（保住它自己的时长），
       但不许推出这一对原来的区间 —— 推出去了就改成在联合区间里等比重排；
    3. 兜底前扫 → 还是重叠就往后推，实在没空间才压到 0.02s。
    """
    n = 0
    total = len(words)
    for i in range(total - 1, 0, -1):
        a, b = words[i - 1], words[i]
        a_end = float(a["end"])
        b_start = float(b["start"])
        if b_start >= a_end:
            continue
        n += 1
        a_dur = max(_MIN_DUR, a_end - float(a["start"]))
        b_dur = max(_MIN_DUR, float(b["end"]) - b_start)
        floor = float(words[i - 2]["end"]) if i >= 2 else float("-inf")
        ceiling = float(words[i + 1]["start"]) if i + 1 < total else float("inf")

        # 1) 前一个字整体前移（保时长）
        new_end = b_start
        new_start = new_end - a_dur
        if new_start >= floor:
            a["start"], a["end"] = new_start, new_end
            continue

        # 2) 前面挤满 → 后一个字整体往后推（保时长）
        new_b_start = a_end
        new_b_end = new_b_start + b_dur
        if new_b_end > ceiling:
            # 推不出去 → 这一对在原来的联合区间里等比重排
            u0 = min(float(a["start"]), b_start)
            u1 = min(ceiling, max(a_end, float(b["end"])))
            span = max(_MIN_DUR, u1 - u0)
            k = span / max(_MIN_DUR, a_dur + b_dur)
            a_dur *= k
            b_dur *= k
            new_end = u0 + a_dur
            a["start"], a["end"] = u0, new_end
            new_b_start = new_end
            new_b_end = new_b_start + b_dur
        b["start"], b["end"] = new_b_start, new_b_end

    # 3) 兜底前扫：还有重叠（多半是上面往后推造成的）就往后推
    for i in range(1, total):
        a, b = words[i - 1], words[i]
        a_end = float(a["end"])
        if float(b["start"]) >= a_end:
            continue
        n += 1
        b_dur = max(_MIN_DUR, float(b["end"]) - float(b["start"]))
        ceiling = float(words[i + 1]["start"]) if i + 1 < total else float("inf")
        new_start = a_end
        new_end = new_start + b_dur
        if new_end > ceiling:
            # 没空间就压一点，但别压成 0.02s
            new_end = max(new_start + _MIN_DUR, ceiling)
            new_start = max(a_end, new_end - b_dur)
        b["start"], b["end"] = new_start, new_end
    return n


def _dump_debug(words: list[dict], prepared: list[dict], n_fixed: int = 0) -> None:
    """把排序前后的词序落盘，并报告「排序把文本顺序打乱」的位置。"""
    inv = []
    prev = -1
    for i, w in enumerate(words):
        o = w.get("_ord", -1)
        if o < prev:
            inv.append(
                {
                    "at": i,
                    "ord": o,
                    "prev_ord": prev,
                    "word": w.get("word"),
                    "start": w.get("start"),
                    "end": w.get("end"),
                    "seg": w.get("seg"),
                    "win": w.get("_win"),
                }
            )
        prev = o
    data = {
        "inversions": inv,
        "words": words,
        "windows": [
            {"seg": p.get("seg"), "start": p["t1"], "end": p["t2"], "text": p["text"][:80]}
            for p in prepared
        ],
    }
    Path(_DEBUG_DUMP).write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"[align][debug] 文本顺序错位 {len(inv)} 处 / 时间重叠修了 {n_fixed} 处 → {_DEBUG_DUMP}"
    )


def _chars_to_words(text: str, char_time: dict[int, tuple[float, float]], no_space: bool) -> list[dict]:
    """把字符级时间拼成词级时间。

    日/中文逐字成词；其它语言按空格切词（空格本身不计入词）。

    按空格分词的语言（英/韩等）会在每个词上标 ``sp``，表示「这个词前面
    原本有一个空格」。排版时要把这个空格补回去，否则拼出来会是
    ``Okayguys,we'reback.`` 这种没有空格的怪东西。

    日语走逐字成词这条路，没有 ``sp``，但原文里的空格同样不能丢：
    空格会挂在下一个字的前面（词 = ``" C"``），排版层再把行首空格去掉。
    以前这里是直接丢掉 —— 日语里的拉丁专名全被粘在一起
    （CIRCUS PANIC!!! → CIRCUSPANIC!!!）。
    """
    words: list[dict] = []
    buf: list[str] = []
    buf_cdx: list[int] = []
    space_before = False
    # 日语路径（no_space=True）里，原文里的空格不能丢：丢了拉丁专名会被粘在一起
    # （CIRCUS PANIC!!! → CIRCUSPANIC!!!）。空格没有 CTC 时间戳（_clean_char 跳过），
    # 所以把它挂到下一个词的前面，只影响文本，不影响时间。
    pending_space = False

    def flush():
        nonlocal space_before, pending_space
        if not buf:
            return
        starts = [char_time[c][0] for c in buf_cdx if c in char_time]
        ends = [char_time[c][1] for c in buf_cdx if c in char_time]
        text_w = (" " if pending_space else "") + "".join(buf)
        item: dict = {"word": text_w}
        if starts and ends:
            item["start"] = min(starts)
            item["end"] = max(ends)
        else:
            # 对不上时间的字**也要留下**，交给 _interpolate_missing 插值补齐。
            # 以前这里是直接丢掉，字幕会缺点字
            # （实测 VOCALOID 教程里 3741 个字只出了 2914 个词，丢了 22%）。
            item["start"] = None
            item["end"] = None
        if not no_space:
            item["sp"] = space_before
        words.append(item)
        buf.clear()
        buf_cdx.clear()
        space_before = False
        pending_space = False

    for cdx, ch in enumerate(text):
        if ch == " ":
            flush()
            if not no_space:
                space_before = True
            else:
                # 日语路径：空格挂到下一个词的前面（词本身仍然逐字输出）
                pending_space = True
            continue
        buf.append(ch)
        buf_cdx.append(cdx)
        if no_space:
            flush()
    flush()

    # 对齐不上的字（词表外/被跳过）用邻居插值补上，避免字幕缺点
    _interpolate_missing(words)
    return words


def _interpolate_missing(words: list[dict]) -> None:
    """给没有时间的词补一个估计值（用前后词的中点）。"""
    if not words:
        return
    known = [i for i, w in enumerate(words) if w.get("start") is not None]
    if not known:
        for w in words:
            w["start"] = 0.0
            w["end"] = 0.05
        return
    for i, w in enumerate(words):
        if w.get("start") is not None:
            continue
        prev = next((k for k in reversed(known) if k < i), None)
        nxt = next((k for k in known if k > i), None)
        if prev is not None and nxt is not None:
            t = (words[prev]["end"] + words[nxt]["start"]) / 2
        elif prev is not None:
            t = words[prev]["end"]
        else:
            t = words[nxt]["start"]
        w["start"] = t
        w["end"] = t + 0.05

    # 兜底：结束时间必须晚于开始时间。
    # CTC 给出的单字时间偶尔会越界（end < start），
    # 非法区间一路传到字幕层，会让断句和排序全乱。
    for w in words:
        s, e = w.get("start"), w.get("end")
        if s is None or e is None:
            continue
        if e <= s:
            w["end"] = float(s) + 0.05
