#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
GPU 版 WhisperX 字幕提取（独立于 Subtitle Edit 运行）

背景：Subtitle Edit 内置的 WhisperX 是官方 CPU-only 打包版（内置 torch 2.8.0+cpu），
加 --device cuda 会在 VAD 阶段直接报 "Torch not compiled with CUDA enabled"。
这个脚本用同一套 WhisperX 代码 + CUDA 版 torch，直接跑你的显卡。

## 时间轴为什么这样设计

「对齐器在长静音后的重新起句处会漂移」的根因是：**识别块（ASR clip）的边界
不落在真实发声点上**。强制对齐器把窗口里第一个词钉在窗口起点、又无法表达
窗口内部的长静音，所以只要识别块跨过一段长静音，块内「重新起句」那一段的
起算点就必然错。

这里的做法是：**整条时间轴只认 VAD 的语音区间**（见 timeline.py）。
  * 识别块在「静音 >= --clip-gap」处断开，块起点 = 某段语音的起点；
  * 对齐窗口两端锚定到 VAD 语音区间，而不是 faster-whisper 的词级时间戳；
  * 对齐后把落在语音区间外的字吸附回边界；
  * 最后跑一次漂移自检，把「重新起句处字幕迟到了多少秒」直接报出来。

用法：
    python transcribe.py "D:\\视频.mp4"                    # 日语，默认输出到视频同目录
    python transcribe.py "D:\\视频.mp4" --lang zh
    python transcribe.py "D:\\视频.mp4" --out "D:\\字幕"
    python transcribe.py "D:\\视频.mp4" --no-align          # 跳过词级对齐（更快，时间轴较粗）
    python transcribe.py "D:\\a.mp4" "D:\\b.mp4"            # 一次处理多个
"""

from __future__ import annotations

import argparse
import gc
import json as _json
import os
import sys
import time
from pathlib import Path


# ---- 资源占用控制（必须在 numpy / torch 导入之前生效）--------------------
# numpy / OpenBLAS / torch 都会在「导入时」按全部核心建自己的线程池，之后再改
# 环境变量就不生效了（torch 还能用 torch.set_num_threads 补救，BLAS 不行）。
# 所以这里在模块最前面先从命令行预读 --cpu-threads 把线程数钉住。
def _preset_threads_from_argv() -> int | None:
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--cpu-threads" and i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                return None
        if a.startswith("--cpu-threads="):
            try:
                return int(a.split("=", 1)[1])
            except ValueError:
                return None
    return None


_PRE_THREADS = _preset_threads_from_argv()
if _PRE_THREADS and _PRE_THREADS > 0:
    for _v in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[_v] = str(_PRE_THREADS)

# HuggingFace 的默认缓存落在 C 盘用户目录（%USERPROFILE%\.cache\huggingface），
# 但项目里的模型全都放在 asr/models/。把 HF 缓存也指到项目内，
# 以后自动下载新语言的对齐模型时就不会又散落到 C 盘。
os.environ.setdefault(
    "HF_HOME", str(Path(__file__).resolve().parent / "models" / "hf_cache")
)

import numpy as np

# 控制台用 UTF-8，避免 Windows 默认 GBK 码页把中文日志显示成乱码
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL_DIR = ROOT / "models" / "large-v3-turbo"


def _preload_transformers() -> None:
    """在后台线程里把 transformers 预热起来。

    `import transformers` 要 **10~15 秒**（tokenizers / huggingface_hub / safetensors
    一大堆依赖），而词级对齐模型是在识别跑完之后才加载的 —— 那十几秒纯白等。
    放到后台线程，让它和 GPU 上的识别并行跑，这段时间就白赚回来了。
    """
    try:
        import transformers  # noqa: F401
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor  # noqa: F401
    except Exception:  # pragma: no cover
        pass


def _start_preload_thread():
    import threading

    th = threading.Thread(target=_preload_transformers, name="preload-transformers", daemon=True)
    th.start()
    return th

# 各语言的 initial_prompt 预设。
# 作用：让模型学会用「。、」断句（实测句号 14 → 82）。
# 内容必须**中性**：写成带「。」的礼貌体句子即可，不要带品牌名/题材词。
DEFAULT_INITIAL_PROMPTS = {
    "ja": "こんにちは。今日はこの動画の説明です。",
    "zh": "大家好。今天我们来讲解这个视频的内容。",
    "en": "Hello. Today we are going to look at the contents of this video.",
    "ko": "안녕하세요. 오늘은 이 영상에 대해 설명하겠습니다.",
}

# NLTK 自带的 SSRF 防护会拒绝「走代理」的下载（这台机器配了 HTTP(S)_PROXY=127.0.0.1:7897），
# 拿不到 punkt_tab 就没法做词级对齐。实际已经不依赖 punkt，这里只是兜底。
os.environ.setdefault("NLTK_ALLOW_PROXIED_URLOPEN", "1")


# ------------------------------------------------------------------ 环境


def prepare_env() -> list[str]:
    """把 ffmpeg 和 CUDA 动态库目录注入 PATH，返回注入的目录列表。"""
    added: list[str] = []

    # GitHub API 限流（未登录每小时 60 次）会让 torch.hub 拉 Silero VAD 时报
    # "HTTP Error 403: rate limit exceeded"。关掉这个校验即可。
    try:
        import torch.hub

        torch.hub._validate_not_a_forked_repo = lambda *args, **kwargs: None
    except Exception:  # pragma: no cover
        pass

    try:
        import imageio_ffmpeg

        added.append(str(Path(imageio_ffmpeg.get_ffmpeg_exe()).parent))
    except Exception as exc:  # pragma: no cover
        print(f"[warn] 找不到 ffmpeg：{exc}", file=sys.stderr)

    try:
        import torch

        torch_lib = Path(torch.__file__).resolve().parent / "lib"
        if torch_lib.is_dir():
            added.append(str(torch_lib))
    except Exception:
        pass

    try:
        import site

        for sp in site.getsitepackages():
            nvidia = Path(sp) / "nvidia"
            if nvidia.is_dir():
                for pattern in ("*/bin", "*/lib"):
                    added.extend(str(d) for d in nvidia.glob(pattern))
    except Exception:
        pass

    if added:
        os.environ["PATH"] = os.pathsep.join(added + [os.environ.get("PATH", "")])
    return added


def gpu_info() -> str:
    """分别报告 ASR 引擎和 torch 的 GPU 状态。"""
    lines = []
    try:
        import ctranslate2

        n = ctranslate2.get_cuda_device_count()
        lines.append(f"ASR(ctranslate2 {ctranslate2.__version__}) CUDA 设备数: {n}")
    except Exception as exc:  # pragma: no cover
        lines.append(f"ctranslate2 检查失败: {exc}")
    try:
        import torch

        lines.append(
            f"torch {torch.__version__} | torch CUDA 可用: {torch.cuda.is_available()}"
            + (f" | {torch.cuda.get_device_name(0)}" if torch.cuda.is_available() else "")
        )
    except Exception as exc:  # pragma: no cover
        lines.append(f"torch 检查失败: {exc}")
    return " | ".join(lines)


def _set_process_priority(level: str) -> str:
    """把当前进程的优先级调低，方便用户同时用别的软件。"""
    level = (level or "normal").lower()
    if level == "normal":
        return "normal"
    if os.name == "nt":
        import ctypes

        PRIO = {"idle": 0x00000040, "below": 0x00004000, "normal": 0x00000020}
        cls = PRIO.get(level)
        if cls is None:
            return "normal"
        try:
            # 注意：GetCurrentProcess 返回的是伪句柄，必须按 c_void_p 传，
            # 直接用 ctypes 默认的 int 传参会截断句柄，SetPriorityClass 静默失败
            # （优先级看起来设了，实际还是 Normal）。
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k32.SetPriorityClass.restype = ctypes.c_int
            h = k32.GetCurrentProcess()
            if not k32.SetPriorityClass(h, cls):
                return f"normal（设置失败 err={ctypes.get_last_error()}）"
            return level
        except Exception:
            return "normal"
    nice = {"idle": 19, "below": 10}.get(level, 0)
    try:
        os.nice(nice)
        return level
    except Exception:
        return "normal"


class _GpuThrottle:
    """限制 GPU 占空率：干完一块就歇一会儿。

    占空率 duty = 忙时长 / (忙时长 + 歇时长)。干完一块花了 work 秒，
    就歇 work × (1/duty − 1) 秒，占空率正好落在 duty 上。
    duty=1.0 等于不限速（默认）；用户机器上同时还开着别的吃显存的程序时，
    用 0.7 之类能把显卡余量留出来。
    """

    def __init__(self, duty: float = 1.0):
        self.duty = max(0.05, min(1.0, float(duty)))
        self.busy = 0.0
        self.idle = 0.0

    def sleep(self, work: float) -> None:
        if work <= 0:
            return
        self.busy += work
        if self.duty >= 0.999:
            return
        d = work * (1.0 / self.duty - 1.0)
        time.sleep(d)
        self.idle += d

    def summary(self) -> str:
        if self.idle <= 0:
            return "不限速"
        return f"占空率上限 {self.duty:.0%}（忙 {self.busy:.0f}s / 歇 {self.idle:.0f}s）"


def _build_silero_vad(vad_onset: float, vad_offset: float, chunk_size: int, backend: str = "auto"):
    """兼容旧调用：VAD 后端已经挪到 vad.py 了。"""
    from vad import build_vad

    return build_vad(vad_onset, vad_offset, chunk_size, prefer=backend)


# ------------------------------------------------------------------ 识别


def _is_repetition_noise(text: str) -> bool:
    """判断一段文字是不是 ASR 在非语音段上幻觉出来的重复串。

    典型例子：'hhrhrhrhrhrhrhr…'（把示范音源里的人声/哼唱听成了 h-r 交替）。
    判据：去掉标点后，正文 >= 8 个字，且整体是「1~3 个字符重复 4 次以上」。
    """
    import re

    t = re.sub(r"[\s、。！？!?…,.・\-ー〜「」『』]", "", text or "")
    if len(t) < 8:
        return False
    return bool(re.match(r"^(.{1,3}?)\1{3,}$", t, re.S))


def auto_max_cps(segments) -> float:
    """按识别文本的语种自动选「字/秒」上限。

    CJK 一个字的信息量约等于两个拉丁字母，所以同样 12 字/秒对英文太紧：
    字幕会被硬撑到和下一条重叠（Netflix 的建议值是拉丁 20、CJK 13）。
    """
    text = "".join(s.get("text", "") for s in (segments or []))
    letters = [ch for ch in text if not ch.isspace()]
    if not letters:
        return 12.0
    cjk = sum(
        1
        for ch in letters
        if "\u3040" <= ch <= "\u30ff"  # 日文假名
        or "\u4e00" <= ch <= "\u9fff"  # 汉字
        or "\uac00" <= ch <= "\ud7af"  # 韩文
    )
    return 12.0 if (cjk / len(letters)) >= 0.15 else 20.0


def resolve_line_layout(lang: str | None, args) -> tuple[int, int]:
    """按语言决定默认的「每行字数 × 行数」。

    不分词的文字（中日泰）用窄行单行；分词的拉丁文字用行业标准（42 字 × 2 行）。
    韩语虽然按空格分词，但每行 16 字 × 2 行（Netflix 韩语字幕规范）更接近实际观感。
    命令行显式传参时以参数为准。
    """
    from aligner import LANGUAGES_WITHOUT_SPACES

    if lang and lang in LANGUAGES_WITHOUT_SPACES:
        width, count = 25, 1
    elif lang == "ko":
        width, count = 16, 2
    else:
        width, count = 42, 2
    return args.max_line_width or width, args.max_line_count or count


def run_asr(
    model,
    tokenizer,
    audio,
    features,
    clips,
    args,
    initial_prompt: str | None,
    throttle=None,
):
    """跑识别，返回 (段列表, 段→识别块 的映射, 耗时)。

    与旧版最大的区别：**mel 频谱只算一次**。

    faster-whisper 的 `transcribe()` 每次调用都会对**整段音频**重算一遍
    log-mel 频谱（faster_whisper/transcribe.py:916
    `features = self.feature_extractor(audio)`），然后才按 clip_timestamps 切窗口。
    旧版每个识别块调一次 transcribe()，等于把全片频谱重算 N 遍 ——
    实测 670 秒音频 / 28 个识别块，识别阶段 109 秒里大头就在这里。
    现在改成自己调 `generate_segments()`，频谱算一次，所有识别块共用。
    """
    from faster_whisper.transcribe import TranscriptionOptions

    options = TranscriptionOptions(
        beam_size=args.beam_size,
        best_of=5,
        patience=1,
        length_penalty=1,
        repetition_penalty=1,
        no_repeat_ngram_size=0,
        log_prob_threshold=-1.0,
        no_speech_threshold=0.6,
        compression_ratio_threshold=2.4,
        condition_on_previous_text=False,
        prompt_reset_on_temperature=0.5,
        temperatures=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
        initial_prompt=initial_prompt,
        prefix=None,
        suppress_blank=True,
        suppress_tokens=[-1],
        without_timestamps=False,
        # 第一个时间戳必须落在 0.00 —— 识别块的起点就是 VAD 的发声点，
        # 这样「重新起句」的第一个字一定从发声点开始算。
        max_initial_timestamp=0.0,
        word_timestamps=True,
        prepend_punctuations="\"'“¿([{-",
        append_punctuations="\"'.。,，!！?？:：”)]}、",
        multilingual=False,
        max_new_tokens=None,
        clip_timestamps="0",
        # hallucination_silence_threshold 必须关掉：它的「异常词」判据
        # （词长 < 0.133s）是按英文单词标定的，日语里「词」是单字，几乎每段
        # 都会被判成异常；再叠加它的「前导静音」分支会把段整段删掉、
        # 从段中间重新解码，开头 1~2 秒直接丢失。
        hallucination_silence_threshold=None,
        hotwords=args.hotwords,
    )

    t = time.time()
    segments: list[dict] = []
    n_words = 0
    for ci, clip in enumerate(clips):
        t_clip = time.time()
        options.clip_timestamps = f"{clip.start:.3f},{clip.end:.3f}"
        for s in model.generate_segments(features, tokenizer, options, False):
            text = (s.text or "").strip()
            if not text:
                continue
            words = [
                {"word": w.word, "start": float(w.start), "end": float(w.end)}
                for w in (s.words or [])
            ]
            # faster-whisper 永远按 30 秒窗口解码，块不够 30 秒就补零。
            # 解码器会把补零的尾部也当成音频，在那里编出幻觉词，
            # 词的时间戳会越过块的末尾（实测有一段的时间戳整个落在块外
            # 2 秒之后，对齐窗口被钳扁，字幕直接缺点字）。
            # 这里把块外的词丢掉，段的时间也按剩下的词重算。
            inside = [
                w
                for w in words
                if w["end"] > clip.start and w["start"] < clip.end
            ]
            if not inside:
                continue
            if len(inside) != len(words):
                words = inside
                text = "".join(w["word"] for w in words).strip()
                if not text:
                    continue
            n_words += len(words)
            segments.append(
                {
                    "text": text,
                    "start": max(float(s.start), words[0]["start"]),
                    "end": min(float(s.end), words[-1]["end"]),
                    "words": words,
                    "avg_logprob": getattr(s, "avg_logprob", None),
                    "no_speech_prob": getattr(s, "no_speech_prob", None),
                    # 识别块编号跟着段一起走。
                    # 归属只放在一个平行表（clip_of_segment）里会出事：
                    # 后面的幻觉过滤会丢弃段，段的下标会变，
                    # 而平行表不会跟着重排 —— 从被丢弃的那段起，
                    # 后面所有段的识别块归属都会错位一位。
                    # 实测（22 分钟 DTM 教程）：45 段被挂到别的识别块上，
                    # 对齐窗口被钳成 0.2 秒的碎片，596 个字（12.5%）全部失配，
                    # 字幕文字被吸回边界后和时码彻底对不上号。
                    "_clip": ci,
                }
            )
        if args.gpu_pause > 0 and ci + 1 < len(clips):
            time.sleep(args.gpu_pause)
        if throttle is not None:
            # 占空率限速：这一块识别忙了多久，就按比例歇多久。
            throttle.sleep(time.time() - t_clip)
    t_asr = time.time() - t
    print(f"[asr] {len(clips)} 个识别块 → {len(segments)} 段 / {n_words} 词，用时 {t_asr:.1f}s")

    return segments, {"识别": time.time() - t}


def rebuild_clip_map(segments: list[dict], clips: list) -> dict[int, object]:
    """按段当前的顺序重建「段 -> 识别块」的映射。

    段本身带 `_clip`（本次识别）或 `clip`（--use-asr 读回来的 dump），
    归属跟着段走，所以无论中间丢过多少段，这里重建出来的映射都是对的。

    以前这里是靠「段序号 -> clip 对象」的平行表，那个表在幻觉过滤丢弃段之后
    不会重排，于是从被丢弃的那段起，后面所有段的识别块都会错位一位。
    """
    out: dict[int, object] = {}
    for i, seg in enumerate(segments):
        ci = seg.get("_clip", seg.get("clip"))
        if ci is None:
            continue
        try:
            ci = int(ci)
        except (TypeError, ValueError):
            continue
        if 0 <= ci < len(clips):
            out[i] = clips[ci]
    return out


# ------------------------------------------------------------------ CLI


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="transcribe.py",
        description="GPU 版 WhisperX 字幕提取",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("media", nargs="+", help="视频或音频文件（可多个）")
    p.add_argument("--lang", default="ja", help="语言代码，默认 ja（日语）；auto = 自动识别")
    p.add_argument("--model", default=str(DEFAULT_MODEL_DIR), help="ASR 模型目录")
    p.add_argument("--out", default=None, help="输出目录，默认与源文件同目录")
    p.add_argument("--device", default="cuda", help="识别设备 cuda / cpu")
    p.add_argument("--align-device", default=None, help="对齐设备，默认跟 --device 一样")
    p.add_argument("--compute-type", default="float16", help="float16 / float32 / int8")
    p.add_argument(
        "--beam-size",
        type=int,
        default=5,
        help="beam 搜索宽度（默认 5）。2 = 快约 1.1 倍且质量几乎不掉。",
    )
    p.add_argument(
        "--cpu-threads",
        type=int,
        default=4,
        help="CPU 线程数上限（默认 4）。VAD 跑在 CPU 上，不限的话会吃满所有核心。",
    )
    p.add_argument(
        "--gpu-pause",
        type=float,
        default=0.1,
        help="识别块之间让出 GPU 的秒数（默认 0.1）。加间隔可以让显卡不满载，"
        "但会实打实地拖慢整体：11 分钟的片子 28 个块就是 2.7 秒。",
    )
    p.add_argument(
        "--priority",
        default="below",
        choices=["normal", "below", "idle"],
        help="进程优先级（默认 below = 低一点）。",
    )
    p.add_argument("--pause-between", type=float, default=1.0, help="两个视频之间休息几秒")
    p.add_argument("--no-align", action="store_true", help="跳过词级对齐（时间轴较粗）")
    p.add_argument(
        "--align-model-dir",
        default=None,
        help="该语言的 wav2vec2 对齐模型目录（不指定则按语言自动找/下载）",
    )
    p.add_argument(
        "--align-batch",
        type=int,
        default=1,
        help="对齐时一批最多几个窗口（默认 1）。批量前向在本机上会踩到 cuDNN 的"
        "形状病态：同一段 2.14 秒音频，单条跑 0.03 秒、4 条一批要 18 秒（慢 650 倍），"
        "8 条 10 秒一批同样慢 30 倍 —— 整批对齐会从几分钟拖到几十分钟甚至挂死。"
        "单条反而最快（30 秒窗口 0.34 秒，约 88 倍实时），所以默认不批。",
    )
    p.add_argument(
        "--align-batch-seconds",
        type=float,
        default=None,
        help="对齐时一批最多多少秒音频（默认 16）。wav2vec2-large 的注意力是 O(T²)，"
        "一批塞太多会把显存撑爆（8GB 显卡塞 8×30 秒会直接卡死），按音频总长分批更稳。"
        "注意：--align-batch 为 1 时这个参数是空操作，调它不降显存。",
    )
    p.add_argument(
        "--gpu-duty",
        type=float,
        default=1.0,
        help="GPU 占空率上限（0~1，默认 1 = 不限速）。0.7 表示每干完一块就歇一会儿，"
        "把显卡余量留给用户同时在跑的程序。",
    )
    p.add_argument(
        "--align-pad",
        type=float,
        default=0.30,
        help="对齐窗口在 VAD 语音区间前后各留多少秒余量（默认 0.3）",
    )
    p.add_argument(
        "--clip-gap",
        type=float,
        default=0.8,
        help="静音超过多少秒就断开识别块（默认 0.8）。"
        "**这是防漂移的关键**：块起点 = VAD 的发声点，块内不再有长静音。",
    )
    p.add_argument(
        "--clip-max",
        type=float,
        default=30.0,
        help="单个识别块最长多少秒（默认 30，ASR 单次解码上限 30 秒）",
    )
    p.add_argument(
        "--vad-onset", type=float, default=0.5, help="VAD 语音起始阈值（默认 0.5）"
    )
    p.add_argument(
        "--vad-offset",
        type=float,
        default=None,
        help="VAD 的「退出」阈值（silero 的 neg_threshold）。不填 = 用 silero 默认"
        "（起始阈值 -0.15，即 0.35）。填了会改变语音区间的收尾位置。",
    )
    p.add_argument(
        "--vad-backend",
        default="auto",
        choices=("auto", "fast", "stream"),
        help="VAD 引擎：auto=优先用 silero 的批量 sequence 模型（快 16 倍），"
        "stream=whisperx 的逐帧 Silero，fast=只用批量模型（默认 auto）",
    )
    p.add_argument(
        "--vad-max-speech",
        type=int,
        default=30,
        help="silero 单段语音最长多少秒，超过会自动切开（默认 30）",
    )
    p.add_argument(
        "--min-region",
        type=float,
        default=0.8,
        help="VAD 语音区间的最短时长（秒，默认 0.8）。比这短的当换气/误报丢掉，"
        "否则会被单独拿去解码，模型被迫在非语音上编字（实测幻觉出「さようなら。」）。",
    )
    p.add_argument(
        "--min-logprob",
        type=float,
        default=-1.0,
        help="ASR 段的置信度下限（默认 -1.0）。低于它的段按幻觉丢掉。"
        "调更狠（比如 -0.5）能滤掉更多伴奏上的幻听，但背景音乐压过人声时"
        "会连真人说话一起丢掉。",
    )
    p.add_argument("--output-name", default="subtitle", help="输出文件名（不含扩展名）")
    p.add_argument(
        "--name-from-source",
        action="store_true",
        help="用源文件名当输出名（批量跑多支视频时用）",
    )
    p.add_argument(
        "--max-line-width",
        type=int,
        default=None,
        help="每行最大字符数（默认按语言：日/中 25，英语等 42）",
    )
    p.add_argument(
        "--max-line-count",
        type=int,
        default=None,
        help="每条字幕最多几行（默认按语言：日/中 1，英语等 2）",
    )
    p.add_argument("--max-seconds", type=float, default=7.0, help="单条字幕最长秒数（默认 7）")
    p.add_argument("--max-gap", type=float, default=1.2, help="静音间隔超过多少秒就断句（默认 1.2）")
    p.add_argument(
        "--max-cps",
        type=float,
        default=None,
        help="字幕的最大字/秒（默认按文字种类自动：拉丁 20，CJK 12）",
    )
    p.add_argument("--highlight-words", action="store_true", help="逐词高亮")
    p.add_argument(
        "--format",
        default="srt",
        help="输出格式：srt / vtt / txt / tsv / json / aud / all（默认只出 srt）",
    )
    p.add_argument("--dump-atoms", default=None, help="把逐字原子导出为 JSON（调试用）")
    p.add_argument(
        "--dump-asr",
        default=None,
        help="把 ASR 原始结果导出为 JSON；配合 --use-asr 可以跳过识别阶段",
    )
    p.add_argument(
        "--use-asr",
        default=None,
        help="复用 --dump-asr 导出的 ASR 结果，跳过识别阶段（不加载 ASR 模型）",
    )
    p.add_argument(
        "--dump-asr-dir",
        default=None,
        help="按视频名分别导出 ASR 结果到该目录（<视频名>.asr.json）；"
        "配合 --use-asr-dir 可在不重新识别的情况下反复重排字幕",
    )
    p.add_argument(
        "--use-asr-dir",
        default=None,
        help="从该目录按视频名读取 ASR 结果（<视频名>.asr.json），跳过识别阶段",
    )
    p.add_argument(
        "--hotwords", default=None, help="热词提示，空格分隔（如 '初音ミク MIDI'）"
    )
    p.add_argument(
        "--initial-prompt",
        default=None,
        help="给模型的起始提示文本（默认按语言取预设，用 --no-prompt 关闭）",
    )
    p.add_argument("--no-prompt", action="store_true", help="不要任何初始提示")
    p.add_argument(
        "--keep-repetition",
        action="store_true",
        help="保留 ASR 在伴奏/哼唱段上幻觉出来的重复串（默认丢弃）",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="跑漂移自检：把字幕和 VAD 语音区间对照，滞后/超前直接报出来（默认就开）",
    )
    p.add_argument("--no-check", action="store_true", help="关掉漂移自检")
    return p


def main() -> int:
    args = build_parser().parse_args()

    added = prepare_env()
    print(f"[env] 注入 PATH: {', '.join(added) if added else '(无)'}")
    print(f"[gpu] {gpu_info()}")

    # transformers 的 import 要十几秒，放后台和识别并行
    _start_preload_thread()

    model_dir = Path(args.model).expanduser().resolve()
    if not model_dir.is_dir():
        print(f"[error] 模型目录不存在：{model_dir}", file=sys.stderr)
        return 2

    import torch
    from faster_whisper import WhisperModel
    from faster_whisper.tokenizer import Tokenizer
    from whisperx.audio import load_audio

    from aligner import (
        LANGUAGES_WITHOUT_SPACES,
        align_windows,
        load_align_model,
        resolve_align_model_dir,
    )
    from subtitle_writer import (
        build_atoms,
        build_atoms_from_segments,
        build_cues,
        write_srt,
        write_tsv,
        write_txt,
        write_vtt,
    )
    from subtitle_writer import _STATS as writer_stats
    from timeline import (
        build_align_windows,
        build_clips,
        drift_report,
        filter_regions,
        run_vad,
        snap_to_speech,
    )

    # ---- 资源占用控制 ----
    if args.cpu_threads and args.cpu_threads > 0:
        torch.set_num_threads(int(args.cpu_threads))
        try:
            torch.set_num_interop_threads(1)
        except Exception:
            pass
        print(f"[limit] CPU 线程数上限 = {args.cpu_threads}")
    prio = _set_process_priority(args.priority)
    print(f"[limit] 进程优先级 = {prio}")
    throttle = _GpuThrottle(args.gpu_duty)
    if throttle.duty < 0.999:
        print(f"[limit] GPU 占空率上限 = {throttle.duty:.0%}（干完一块歇一会儿）")

    device = args.device
    align_device = args.align_device or device
    try:
        import ctranslate2

        asr_cuda_ok = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        asr_cuda_ok = False
    torch_cuda_ok = torch.cuda.is_available()

    if device.startswith("cuda") and not asr_cuda_ok:
        print("[warn] ctranslate2 找不到 CUDA 设备，识别退回 CPU", file=sys.stderr)
        device = "cpu"
        if args.compute_type == "float16":
            args.compute_type = "float32"
    if align_device.startswith("cuda") and not torch_cuda_ok:
        print("[warn] torch 未编译 CUDA，词级对齐退回 CPU", file=sys.stderr)
        align_device = "cpu"

    # --lang auto 时每支视频都要重新判语言，不能沿用上一支的结论
    requested_lang = None if args.lang in ("auto", "Auto", "") else args.lang
    lang = requested_lang
    initial_prompt = args.initial_prompt

    failures = 0
    media_index = 0
    stages: list[tuple[str, float]] = []

    asr_model = None
    tokenizer = None
    align_models: dict[str, tuple] = {}
    vad_model = None

    for media in args.media:
        src = Path(media).expanduser().resolve()
        if not src.is_file():
            print(f"[error] 文件不存在：{src}", file=sys.stderr)
            failures += 1
            continue
        media_index += 1

        # 每支视频重新决定语言和提示词：--lang auto 时不能沿用上一支的结论
        lang = requested_lang
        video_prompt = initial_prompt
        if video_prompt is None and not args.no_prompt and lang:
            video_prompt = DEFAULT_INITIAL_PROMPTS.get(lang)
            if video_prompt:
                print(f"[asr] {lang} 的初始提示预设：{video_prompt}")

        out_dir = Path(args.out).expanduser().resolve() if args.out else src.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = args.output_name or "subtitle"
        if args.name_from_source:
            stem = src.stem
        elif len(args.media) > 1 and args.out:
            stem = f"{stem}_{media_index}"

        stages.clear()
        print(f"\n{'=' * 60}")
        print(f"[job] {src.name}")
        print(f"[job] 输出目录: {out_dir}")
        if media_index > 1 and args.pause_between > 0:
            time.sleep(args.pause_between)
        print(
            f"[job] device={device} align_device={align_device} "
            f"compute_type={args.compute_type} lang={lang or 'auto'}"
        )
        print("=" * 60)

        t0 = time.time()
        try:
            audio = load_audio(str(src))
            print(f"[step] 音频载入 {len(audio) / 16000:.1f}s，用时 {time.time() - t0:.1f}s")

            # ---- 1) VAD ----
            t = time.time()
            if vad_model is None:
                try:
                    vad_model = _build_silero_vad(
                        args.vad_onset, args.vad_offset, args.vad_max_speech, args.vad_backend
                    )
                except Exception as exc:
                    print(f"[error] VAD 后端初始化失败：{exc}", file=sys.stderr)
                    return 2
                print(f"[vad] 后端 {vad_model.name}")
            regions = run_vad(audio, vad_model, args.vad_onset, args.vad_offset)
            t_vad = time.time() - t
            stages.append(("VAD(CPU)", t_vad))
            speech_total = sum(e - s for s, e in regions)
            print(
                f"[vad] 语音区间 {len(regions)} 段，共 {speech_total:.1f}s"
                f"（占全片 {speech_total / max(1e-6, len(audio) / 16000) * 100:.1f}%），"
                f"用时 {t_vad:.1f}s"
            )

            # ---- 1b) 丢掉太短的语音碎片（换气/误报）----
            regions, n_short = filter_regions(regions, args.min_region)
            if n_short:
                print(
                    f"[vad] 丢掉 {n_short} 段短于 {args.min_region}s 的碎片"
                    "（换气/误报，单独解码容易幻觉出内容）"
                )

            # ---- 2) 识别块（起点锚定在 VAD 发声点）----
            clips, warns = build_clips(regions, args.clip_max, args.clip_gap)
            for w in warns:
                print(f"[vad][warn] {w}")
            print(f"[clip] 切成 {len(clips)} 个识别块（静音 >= {args.clip_gap}s 处断开）")

            # ---- 3) 识别 ----
            segments: list[dict] = []
            clip_of_segment: dict[int, object] = {}
            if args.use_asr or args.use_asr_dir:
                if args.use_asr_dir:
                    use_asr = (
                        Path(args.use_asr_dir).expanduser().resolve() / f"{stem}.asr.json"
                    )
                else:
                    use_asr = Path(args.use_asr).expanduser().resolve()
                if not use_asr.is_file():
                    print(f"[error] --use-asr 文件不存在：{use_asr}", file=sys.stderr)
                    return 2
                blob = _json.loads(use_asr.read_text(encoding="utf-8"))
                regions = [(float(a), float(b)) for a, b in blob.get("speech_intervals", regions)]
                segments = blob["segments"]
                clips = build_clips_from_dump(blob, clips)
                clip_of_segment = rebuild_clip_map(segments, clips)
                print(f"[step] 复用 ASR 结果 {use_asr.name}（跳过识别阶段），{len(segments)} 段")
            else:
                if asr_model is None:
                    t = time.time()
                    asr_model = WhisperModel(
                        str(model_dir),
                        device=device,
                        compute_type=args.compute_type,
                        cpu_threads=args.cpu_threads,
                    )
                    stages.append(("模型加载", time.time() - t))
                    print(f"[step] 模型加载完成，用时 {time.time() - t:.1f}s")
                else:
                    print("[step] 复用已加载的 ASR 模型")

                t = time.time()
                features = asr_model.feature_extractor(audio)
                stages.append(("频谱计算", time.time() - t))
                print(f"[asr] 频谱计算 {time.time() - t:.1f}s（整片只算这一次）")
                if lang is None:
                    # 注意必须用关键字传 features：detect_language 的第一个位置参数是
                    # audio，传错会把整段频谱当成音频再算一遍频谱，然后编码成一个
                    # 巨大的张量 → 直接 CUDA 显存溢出。
                    lang, prob, _ = asr_model.detect_language(features=features)
                    print(f"[asr] 自动识别语言：{lang}（{prob:.2f}）")
                    if video_prompt is None and not args.no_prompt:
                        video_prompt = DEFAULT_INITIAL_PROMPTS.get(lang)
                if tokenizer is None:
                    tokenizer = Tokenizer(
                        asr_model.hf_tokenizer,
                        asr_model.model.is_multilingual,
                        task="transcribe",
                        language=lang,
                    )
                segments, timing = run_asr(
                    asr_model,
                    tokenizer,
                    audio,
                    features,
                    clips,
                    args,
                    video_prompt,
                    throttle=throttle,
                )
                stages.append(("识别 ASR(GPU)", timing["识别"]))
                print(f"[step] 识别完成，{len(segments)} 段，用时 {timing['识别']:.1f}s")

            # ---- 4) 幻觉过滤 ----
            if not args.keep_repetition:
                kept = []
                dropped = 0
                shown = 0
                for seg in segments:
                    if _is_repetition_noise(seg["text"]):
                        dropped += 1
                        continue
                    # 置信度太低的段多半是幻觉（识别模型自己都不确定听到了什么）。
                    # 实测 DTM 教程里 0.5 秒的换气被识别成「さようなら。」，
                    # 那两段的 avg_logprob 是 -0.70。
                    # 但阈值不能太狠：背景音乐压过人声时，真人说话的 logprob
                    # 也会掉到 -1.0 以下，一刀切会把整片字幕清空。
                    lp = seg.get("avg_logprob")
                    if lp is not None and lp < args.min_logprob:
                        dropped += 1
                        if shown < 8:
                            shown += 1
                            print(
                                f"       低置信度段 {float(seg['start']):7.1f}-{float(seg['end']):7.1f}"
                                f"  logprob={lp:.2f}  {seg['text'][:30]!r}"
                            )
                        continue
                    kept.append(seg)
                if dropped:
                    print(f"[asr] 丢弃 {dropped} 段幻觉（伴奏/换气上的重复串或低置信度）")
                if segments and not kept:
                    # 宁可给一份需要修的字幕，也不要给一个空文件：
                    # 空文件在 Subtitle Edit 里看不出问题，只会让人以为程序没跑。
                    print(
                        "[asr][warn] 幻觉过滤把**所有**段都过滤掉了，已保留原始结果。\n"
                        "         多半是语言选错了（试试 --lang auto），或者背景音乐压过了人声。\n"
                        "         也可以调低 --min-logprob 看看效果。"
                    )
                    kept = list(segments)
                segments = kept

            # 识别块归属跟着段走：无论中间丢过多少段，重建出来的映射都是对的。
            # （幻觉过滤会丢弃段、改变段的下标，不重建就会整体错位一位。）
            clip_of_segment = rebuild_clip_map(segments, clips)

            dump_path = args.dump_asr
            if args.dump_asr_dir:
                ddir = Path(args.dump_asr_dir).expanduser().resolve()
                ddir.mkdir(parents=True, exist_ok=True)
                dump_path = str(ddir / f"{stem}.asr.json")
            if dump_path:
                dump_segments = []
                for seg in segments:
                    d = dict(seg)
                    # 归属直接取段自带的编号，不再用 id(clip) 反查 ——
                    # 对象身份做 key 太脆（clip 列表一旦被重建就全对不上）。
                    d["clip"] = d.pop("_clip", d.get("clip"))
                    dump_segments.append(d)
                Path(dump_path).write_text(
                    _json.dumps(
                        {
                            "segments": dump_segments,
                            "speech_intervals": [list(r) for r in regions],
                            "clips": [{"start": c.start, "end": c.end} for c in clips],
                            "language": lang,
                        },
                        ensure_ascii=False,
                        indent=1,
                    ),
                    encoding="utf-8",
                )
                print(f"[dump] ASR 原始结果已写入 {dump_path}")

            # 识别模型常驻显存（约 2.8 GB）。对齐阶段还要再吃 3 GB 以上，
            # 8 GB 卡上两者叠在一起会把显存顶到 7.7 GB，触发 WDDM 换页：
            # GPU 前向从 0.03 秒变成 200 秒以上，整批卡死（实测 11 分钟没有 SRT）。
            # 所以对齐之前先把识别模型放掉 —— 下一支视频要再识别时重新加载就行。
            if not args.no_align and asr_model is not None and align_device.startswith("cuda"):
                asr_model = None
                tokenizer = None
                gc.collect()
                try:
                    torch.cuda.empty_cache()
                except Exception:
                    pass
                print("[mem] 识别模型已从显存释放，显存交给对齐阶段")

            # ---- 5) 词级对齐 ----
            words: list[dict] = []
            if not args.no_align:
                t = time.time()
                alang = lang or "ja"
                if alang not in align_models:
                    mdir = resolve_align_model_dir(alang, ROOT, args.align_model_dir)
                    if mdir is None and args.align_model_dir:
                        print(
                            f"[error] --align-model-dir 不存在：{args.align_model_dir}",
                            file=sys.stderr,
                        )
                        return 2
                    t_load = time.time()
                    if mdir is None:
                        print(
                            f"[align] 本地没有 {alang} 的对齐模型，将从 HuggingFace 自动下载"
                            "（约 1.2 GB，首次运行较慢；也可以手动放到 "
                            f"models/align/{alang}）",
                            file=sys.stderr,
                        )
                    align_models[alang] = load_align_model(alang, align_device, mdir)
                    stages.append(("对齐模型加载", time.time() - t_load))
                    lt = align_models[alang][1].get("load_timings") or {}
                    print(
                        f"[align] 对齐模型 {mdir.name if mdir else alang + '(自动下载)'} "
                        f"@ {align_device} (lang={alang})，加载 {time.time() - t_load:.1f}s"
                        + (
                            f"（读词表 {lt.get('processor', 0):.1f}s / "
                            f"反序列化 {lt.get('from_pretrained', 0):.1f}s / "
                            f"上显卡 {lt.get('to_device', 0):.1f}s）"
                            if lt
                            else ""
                        )
                    )
                amodel, ameta = align_models[alang]

                # 对齐窗口：按每一组自己的词时间定，不按语速撑
                # （日语真实语速 7~10 字/秒，代码里原来按 4 字/秒算，
                #   窗口被撑长 2~3 倍，把邻居的语音吞进来 → 字被压成 0.02s
                #   → 一条字幕 50 字/秒）
                windows = build_align_windows(
                    segments,
                    clip_of_segment,
                    pad=args.align_pad,
                )
                t_al = time.time()
                # --align-batch-seconds 只在 --align-batch > 1 时才有意义。
                # 显式给了却没效果的时候直接说清楚，别让人以为降显存成功了。
                align_batch_seconds = args.align_batch_seconds
                if align_batch_seconds is None:
                    align_batch_seconds = 16.0
                elif args.align_batch <= 1:
                    print(
                        f"[warn] --align-batch-seconds {align_batch_seconds:g} 在 "
                        f"--align-batch {args.align_batch} 下是空操作，没有作用。"
                        "要降显存请用两趟跑法，或缩短 --clip-max。"
                    )
                words = align_windows(
                    windows,
                    amodel,
                    ameta,
                    audio,
                    device=align_device,
                    batch_size=args.align_batch,
                    max_batch_seconds=align_batch_seconds,
                    throttle=throttle.sleep,
                )
                t_align = time.time() - t_al
                stages.append(("词级对齐(GPU)", t_align))
                print(
                    f"[align] {len(windows)} 个对齐窗口 → {len(words)} 个词级时间戳，"
                    f"用时 {t_align:.1f}s"
                )

                # ---- 6) 吸附回语音区间（最后一道保险）----
                t = time.time()
                snap = snap_to_speech(words, regions)
                stages.append(("时码吸附", time.time() - t))
                if snap["snapped"]:
                    print(
                        f"[fix] {snap['snapped']} 个词原本落在语音区间外，"
                        f"已吸回边界（最大位移 {snap['max_shift']:.2f}s）"
                    )

            # ---- 7) 断句 + 输出 ----
            if words:
                atoms = build_atoms({"segments": [{"words": words}]})
            else:
                atoms = build_atoms_from_segments(segments)
            if args.dump_atoms:
                Path(args.dump_atoms).write_text(
                    _json.dumps(
                        [
                            {
                                "text": a.text,
                                "start": a.start,
                                "end": a.end,
                                "punct": a.punct,
                                "latin": a.latin,
                            }
                            for a in atoms
                        ],
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                print(f"[dump] 原子已写入 {args.dump_atoms}")

            produced_files: list[Path] = []
            max_line_width, max_line_count = resolve_line_layout(lang, args)
            formats = (
                ["srt", "vtt", "txt", "tsv", "json", "aud"]
                if args.format == "all"
                else [args.format]
            )
            for fmt in formats:
                if fmt in ("srt", "vtt", "txt", "tsv"):
                    cues = build_cues(
                        atoms,
                        max_width=max_line_width,
                        max_count=max_line_count,
                        max_seconds=args.max_seconds,
                        max_gap=args.max_gap,
                        highlight=args.highlight_words,
                        speech=regions,
                        max_cps=args.max_cps or auto_max_cps(segments),
                    )
                    writer_fn = {"srt": write_srt, "vtt": write_vtt, "txt": write_txt, "tsv": write_tsv}[fmt]
                    target = out_dir / f"{stem}.{fmt}"
                    writer_fn(cues, target)
                    produced_files.append(target)
                    if fmt == "srt":
                        n_fill = writer_stats.get("filled_gaps", 0)
                        if n_fill:
                            print(f"[fix] 补上 {n_fill} 处「说话中字幕断档」")
                            writer_stats["filled_gaps"] = 0
                else:
                    from whisperx.utils import get_writer

                    result = {
                        "segments": [{"text": s["text"], "start": s["start"], "end": s["end"],
                                      "words": s["words"]} for s in segments],
                        "language": lang,
                    }
                    writer = get_writer(fmt, str(out_dir))
                    writer(result, str(src), {"max_line_width": max_line_width})
                    produced = out_dir / f"{src.stem}.{fmt}"
                    if produced.exists():
                        produced.replace(out_dir / f"{stem}.{fmt}")
                    produced_files.append(out_dir / f"{stem}.{fmt}")

            # ---- 8) 漂移自检 ----
            if not args.no_check:
                srt = out_dir / f"{stem}.srt"
                if srt.exists():
                    report = check_drift_file(srt, regions, segments)
                    print_report(report)

            elapsed = time.time() - t0
            print(f"[ok] 总用时 {elapsed:.1f}s")
            if stages:
                print("[time] 分阶段耗时：")
                for _name, _sec in stages:
                    print(f"[time]   {_name:<16} {_sec:7.2f}s")
            for f in produced_files:
                if f.exists():
                    print(f"[ok] {f}")
        except Exception as exc:
            import traceback

            traceback.print_exc()
            print(f"[fail] {src.name}: {exc}", file=sys.stderr)
            failures += 1

    return 1 if failures else 0


def build_clips_from_dump(blob: dict, fallback):
    """从 --dump-asr 的文件里还原识别块（--use-asr 时用）。"""
    from timeline import Clip

    raw = blob.get("clips") or []
    if not raw:
        return fallback
    return [
        Clip(start=float(c["start"]), end=float(c["end"]), regions=[]) for c in raw
    ]


def check_drift_file(srt_path: Path, regions, segments=None) -> dict:
    """读回生成的 srt，和 VAD 语音区间对照，做漂移自检。"""
    import re

    from timeline import drift_report

    ts = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})")
    cues = []
    for block in srt_path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = [x for x in block.strip().split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = ts.search(lines[1])
        if not m:
            continue

        def t(i):
            h, mi, s, ms = (int(m.group(i + k)) for k in range(4))
            return h * 3600 + mi * 60 + s + ms / 1000

        cues.append(_Cue(t(1), t(5), " ".join(lines[2:])))
    return drift_report(cues, regions, segments)


class _Cue:
    __slots__ = ("start", "end", "text")

    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text


def print_report(report: dict) -> None:
    """把漂移自检结果打印出来。

    分成两类报：
      * **滞后** —— 识别确实有内容，字幕却落在后面（真·时间轴漂移）
      * **识别不出** —— 识别结果里这一段本来就是空的（伴奏/演示音乐，
        模型转不出来；这不是时间轴的锅）
    """
    rs = report.get("restarts") or []
    late = [r for r in rs if r.get("status") == "late"]
    missing = [r for r in rs if r.get("status") == "missing"]
    outside = report.get("outside") or []
    print(f"[check] 重新起句点 {len(rs)} 处")
    if not late:
        print("[check] 重新起句处字幕都在 0.8s 内出现 ✓")
    for r in late:
        print(
            f"[check][warn] 静音 {r['gap']:.2f}s 后的重新起句（{r['t']:.2f}s）"
            f"滞后 {r['lag']:+.2f}s：{r['text'][:24]}"
        )
    if missing:
        print(
            f"[check][info] {len(missing)} 处重新起句**识别不出内容**"
            "（伴奏/演示音乐被当成语音，模型转不出来；不是时间轴的问题）"
        )
        for r in missing[:5]:
            gap = f"空了 {r['lag']:.1f}s" if r.get("lag") is not None else "整段没字幕"
            print(f"         {r['t']:8.2f}s  静音 {r['gap']:.2f}s 后  {gap}")
    if outside:
        print(f"[check][warn] 有 {len(outside)} 条字幕整条落在语音区间之外")
    if report.get("max_lag"):
        print(f"[check] 最大滞后 {report['max_lag']:+.2f}s")


if __name__ == "__main__":
    sys.exit(main())
