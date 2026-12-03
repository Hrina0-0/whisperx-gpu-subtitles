#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VAD：silero 的两条路径，速度差 16 倍。

## 为什么单独拆一个模块

silero v6 的**流式**模型是「每 512 个采样点（32ms）推理一次」，670 秒的音频要调
两万多次模型。实测（DTM 教程，197s 音频）：

| 路径 | 耗时 | 每帧 |
|---|---|---|
| torch 流式（1 线程） | 11.5s | 1.86 ms |
| torch 流式（4 线程，whisperx 默认） | 26.5s | 4.30 ms |
| onnx 流式 | 7.3s | 1.18 ms |
| **sequence onnx（本模块的快路径）** | **1.6s** | **0.27 ms** |

注意线程越多越慢：每次只推 512 个采样点，线程同步开销比计算本身还大。

## 快路径怎么来的

silero v6 自带一个 `silero_vad_16k_sequence.onnx`，把
「上下文 64 + 本帧 512」拼成一行，一口气推 `max_frames` 帧，
最后用同一个 `get_speech_timestamps_from_probs` 状态机转成时间段。
官方注释写明它产出的是**逐位一致**的逐帧概率。

参数必须和 whisperx 的 `Silero.__call__` 完全一致
（`threshold=vad_onset`、`max_speech_duration_s=chunk_size`），
否则区间会有差别。

## 兜底

本地找不到 sequence 模型（老版本 silero 缓存 / 没装 onnxruntime）时，
自动回落到 whisperx 自带的 `Silero`，行为与重构前完全一致，只是慢。
"""

from __future__ import annotations

import sys
from pathlib import Path

# sequence 模型一次推多少帧。4096 帧 ≈ 131s 音频，内存约 9MB。
_DEFAULT_MAX_FRAMES = 4096

# sequence 版 ONNX 模型的文件名（silero v6 才有）
_SEQUENCE_ONNX = "silero_vad_16k_sequence.onnx"


# 项目内的 silero 仓库（models/silero-vad）
# 刻意放在项目里：torch.hub 的缓存在 C 盘用户目录下，清缓存 / 换机器 / 断网
# 都会让 VAD 直接不可用，而 VAD 决定整条时间轴。
_PROJECT_HUB = Path(__file__).resolve().parent / "models" / "silero-vad"


def _find_hub_dir() -> Path | None:
    """找 silero 仓库目录：先项目内，再 torch.hub 缓存（都不联网）。"""
    if (_PROJECT_HUB / "hubconf.py").exists():
        return _PROJECT_HUB
    try:
        import torch
    except Exception:
        return None
    hub_dir = Path(torch.hub.get_dir())
    for p in sorted(hub_dir.glob("snakers4_silero-vad*")):
        if (p / "hubconf.py").exists():
            return p
    return None


def _import_sequence_module(hub: Path):
    """把 <hub>/src 挂到 sys.path，返回 silero_vad.sequence_vad 模块。"""
    src = hub / "src"
    if not (src / "silero_vad" / "sequence_vad.py").exists():
        return None
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    try:
        from silero_vad import sequence_vad  # noqa: PLC0415
    except Exception:
        return None
    return sequence_vad


class VadBackend:
    """统一入口：``segments(audio) -> [(起, 止), ...]``，单位秒。"""

    name = "?"

    def segments(self, audio) -> list[tuple[float, float]]:  # pragma: no cover
        raise NotImplementedError


class SequenceOnnxVad(VadBackend):
    """快路径：silero v6 的 sequence 版 ONNX 模型。"""

    name = "silero-seq-onnx"

    def __init__(
        self,
        hub: Path,
        onset: float = 0.5,
        offset: float | None = None,
        max_speech_s: float = 30.0,
        max_frames: int = _DEFAULT_MAX_FRAMES,
    ):
        import numpy as np
        import onnxruntime  # noqa: F401  (确认装了)

        seq_mod = _import_sequence_module(hub)
        if seq_mod is None:
            raise RuntimeError("silero_vad.sequence_vad 不可用")
        model_path = hub / "src" / "silero_vad" / "data" / _SEQUENCE_ONNX
        if not model_path.exists():
            raise FileNotFoundError(model_path)

        self._np = np
        self._model = seq_mod.SileroVADSequence(str(model_path), max_frames=max_frames)
        self._get_ts = seq_mod.get_speech_timestamps_sequence
        self._onset = onset
        self._offset = offset
        self._max_speech_s = max_speech_s

    def segments(self, audio) -> list[tuple[float, float]]:
        np = self._np
        arr = audio if isinstance(audio, np.ndarray) else np.asarray(audio)
        arr = np.ascontiguousarray(arr, dtype=np.float32).reshape(-1)
        tss = self._get_ts(
            arr,
            self._model,
            sampling_rate=16000,
            threshold=self._onset,
            neg_threshold=self._offset,
            max_speech_duration_s=self._max_speech_s,
            return_seconds=True,
        )
        return sorted((float(t["start"]), float(t["end"])) for t in tss)


class WhisperxSileroVad(VadBackend):
    """兜底路径：whisperx 自带的 Silero（逐帧推理，慢但到处都能跑）。

    参数和快路径**完全一致**（neg_threshold=None → silero 默认 threshold-0.15），
    两条路径只差推理引擎，区间边界只会有 ONNX/TorchScript 的浮点误差（~1 帧）。
    """

    name = "silero-stream-torch"

    def __init__(
        self,
        vad_onset: float = 0.5,
        vad_offset: float | None = None,
        chunk_size: int = 30,
    ):
        import torch
        from whisperx.vads.silero import Silero

        local = _find_hub_dir()
        if local is None:
            raise RuntimeError(
                "本地没有 silero VAD 模型（项目内 models/silero-vad 或 torch.hub 缓存）"
            )

        orig_load = torch.hub.load

        def _patched(*a, **kw):
            # whisperx 会去 github 校验仓库，网络不通会直接把流程打死；
            # 本地缓存已经有了，直接从本地加载。
            if kw.get("repo_or_dir") in ("snakers4/silero-vad", "snakers4/silero-vad:master"):
                kw = dict(kw)
                kw.pop("repo_or_dir", None)
                kw.pop("source", None)
                return orig_load(repo_or_dir=str(local), source="local", *a, **kw)
            return orig_load(*a, **kw)

        torch.hub.load = _patched
        try:
            self._model = Silero(
                vad_onset=vad_onset, vad_offset=vad_offset or 0.363, chunk_size=chunk_size
            )
        finally:
            torch.hub.load = orig_load
        self._onset = vad_onset
        self._offset = vad_offset
        self._chunk = chunk_size

    def segments(self, audio) -> list[tuple[float, float]]:
        tss = self._model.get_speech_timestamps(
            audio,
            model=self._model.vad_pipeline,
            sampling_rate=16000,
            max_speech_duration_s=self._chunk,
            threshold=self._onset,
            neg_threshold=self._offset,
        )
        return sorted(
            (float(t["start"]) / 16000, float(t["end"]) / 16000) for t in tss
        )


def build_vad(
    onset: float = 0.5,
    offset: float | None = None,
    max_speech_s: float = 30.0,
    prefer: str = "auto",
) -> VadBackend:
    """建一个 VAD 后端。

    ``prefer``:
      * ``auto``    —— 有 sequence 模型就用快的，否则回落到流式
      * ``fast``    —— 只用 sequence 模型（没有就报错）
      * ``stream``  —— 只用 whisperx 的流式 Silero
    """
    hub = _find_hub_dir()
    if prefer in ("auto", "fast") and hub is not None:
        try:
            return SequenceOnnxVad(hub, onset, offset, max_speech_s)
        except Exception as exc:  # 缺 onnxruntime / 模型文件 → 回落
            if prefer == "fast":
                raise
            print(f"[vad] sequence 模型不可用（{exc}），回落到流式 Silero")
    if hub is None:
        raise RuntimeError("本地没有 silero VAD 缓存，需要联网下载")
    return WhisperxSileroVad(onset, offset, int(max_speech_s))
