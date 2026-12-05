#!/usr/bin/env bash
# 一键装环境：建虚拟环境、装依赖、下识别模型。
#
#     bash scripts/setup_env.sh
#
# 和 setup_env.ps1 做同一件事，只是给 Linux / macOS 用：
#   * 找一个 Python 3.13（版本不对就停下来说清楚）
#   * 预检 NVIDIA 显卡、磁盘空闲（不足 25GB 就停下）
#   * 装依赖：torch 从 PyTorch 的 cu128 源装，其余从 PyPI 装
#   * 只下识别模型（约 1.5 GB）；对齐模型等识别出语种再补那一份
#
# 换源不用改仓库里的文件：requirements-torch.txt 里那行 --index-url 会覆盖
# 命令行的 --index-url 和 PIP_INDEX_URL，所以这里先把那行去掉再命令行传源。
#
# 选项：
#   --official          官方源优先（默认是镜像优先、官方源兜底）
#   --lang ja,en        预装哪些语种的对齐模型（默认只装识别模型）
#   --skip-models       只装环境，不下模型
#   --force             删掉已有的虚拟环境重建

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/asr/.venv"
PY="$VENV/bin/python"
REQ_TORCH="$ROOT/requirements-torch.txt"
REQ_MAIN="$ROOT/requirements.txt"
LOG="$VENV/install.log"
MIN_FREE_GB=25

OFFICIAL_FIRST=0
LANGS=""
SKIP_MODELS=0
FORCE=0
TORCH_INDEX=""
PYPI_INDEX=""

while [ $# -gt 0 ]; do
    case "$1" in
        --official) OFFICIAL_FIRST=1 ;;
        --lang) LANGS="${2:-}"; shift ;;
        --skip-models) SKIP_MODELS=1 ;;
        --force) FORCE=1 ;;
        --torch-index) TORCH_INDEX="${2:-}"; shift ;;
        --pypi-index) PYPI_INDEX="${2:-}"; shift ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "[stop] 未知参数：$1" >&2; exit 2 ;;
    esac
    shift
done

say()  { echo "[step] $*"; }
note() { echo "[note] $*"; }
stop() { echo "[stop] $*" >&2; exit 2; }

# ---------------------------------------------------------------- Python 3.13

PYBIN=""
for cand in python3.13 python3 python; do
    command -v "$cand" >/dev/null 2>&1 || continue
    ver="$("$cand" -c 'import sys;print("%d.%d" % sys.version_info[:2])' 2>/dev/null | head -n1 || true)"
    [ -n "$ver" ] || continue
    if [ "$ver" = "3.13" ]; then PYBIN="$cand"; break; fi
    note "跳过 $cand（版本 $ver，不是 3.13）"
done
[ -n "$PYBIN" ] || stop "找不到 Python 3.13。请先装 Python 3.13 再跑一次。"

# ---------------------------------------------------------------- 预检

say "预检"
if ! command -v nvidia-smi >/dev/null 2>&1; then
    stop "没有检测到 NVIDIA 显卡。这个工具需要 NVIDIA 显卡（显存 8GB 及以上）才能跑词级对齐。"
fi
VRAM_MB="$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -n1 || echo 0)"
say "显卡显存：$((VRAM_MB / 1024)) GB"

FREE_GB="$(df -BG "$ROOT" | awk 'NR==2 {gsub(/G/, "", $4); print $4}')"
if [ -n "$FREE_GB" ] && [ "$FREE_GB" -lt "$MIN_FREE_GB" ]; then
    stop "磁盘空闲只有 ${FREE_GB} GB，不够 ${MIN_FREE_GB} GB。请先清出空间（不要自己删用户的文件，报告缺多少就行）。"
fi
[ -n "$FREE_GB" ] && say "磁盘空闲 ${FREE_GB} GB（需要 ≥ ${MIN_FREE_GB} GB）"

# 下载源：默认镜像优先、官方源兜底（实测官方 PyPI 在国内只有约 21 KB/s，
# 镜像约 9–11 MB/s；官方 huggingface.co 在很多网络下直接 502）。
# --official 反过来；给了 --torch-index / --pypi-index 就只用那一个源。
TORCH_MIRROR="https://mirror.nju.edu.cn/pytorch/whl/cu128"
TORCH_OFFICIAL="https://download.pytorch.org/whl/cu128"
PYPI_MIRROR="https://mirrors.aliyun.com/pypi/simple"
PYPI_OFFICIAL="https://pypi.org/simple"

if [ -n "$TORCH_INDEX" ]; then
    TORCH_INDEXES="$TORCH_INDEX"
elif [ "$OFFICIAL_FIRST" = "1" ]; then
    TORCH_INDEXES="$TORCH_OFFICIAL $TORCH_MIRROR"
else
    TORCH_INDEXES="$TORCH_MIRROR $TORCH_OFFICIAL"
fi
if [ -n "$PYPI_INDEX" ]; then
    PYPI_INDEXES="$PYPI_INDEX"
elif [ "$OFFICIAL_FIRST" = "1" ]; then
    PYPI_INDEXES="$PYPI_OFFICIAL $PYPI_MIRROR"
else
    PYPI_INDEXES="$PYPI_MIRROR $PYPI_OFFICIAL"
fi

# ---------------------------------------------------------------- 虚拟环境

if [ -d "$VENV" ]; then
    if [ "$FORCE" = "1" ]; then
        say "删除旧虚拟环境（--force）"
        rm -rf "$VENV"
    elif [ ! -x "$PY" ]; then
        stop "asr/.venv 已存在但里面没有 python。请删掉 asr/.venv 目录后重跑。"
    else
        say "虚拟环境已存在，跳过创建"
    fi
fi

if [ ! -x "$PY" ]; then
    say "创建虚拟环境（venv + pip，约 5 秒）"
    "$PYBIN" -m venv "$VENV"
fi

# ---------------------------------------------------------------- 装依赖

START=$(date +%s)

# 依次尝试各个源；第一个装成功就停。
# 用法：pip_install "<做什么>" "<源列表，空格分隔>" [pip 参数...]
pip_install() {
    what="$1"; indexes="$2"; shift 2
    for idx in $indexes; do
        say "$what（源：$idx）"
        if "$PY" -m pip install --no-cache-dir --index-url "$idx" "$@" >>"$LOG" 2>&1; then
            grep -E 'Successfully installed' "$LOG" | tail -n1 | sed 's/^/[step] /' || true
            grep -E 'WARNING' "$LOG" | head -n5 | sed 's/^/    /' || true
            return 0
        fi
        note "从 $idx 装失败，换下一个源再试。"
    done
    echo "[stop] $what 失败。原始输出最后 30 行：" >&2
    tail -n 30 "$LOG" >&2
    stop "装依赖失败。"
}

pip_install "升级 pip" "$PYPI_INDEXES" --upgrade pip

say "安装 torch"
TMP_REQ="$(mktemp -t req-torch-XXXXXX.txt)"
trap 'rm -f "$TMP_REQ"' EXIT
grep -v -E '^[[:space:]]*--(index|extra-index)-url' "$REQ_TORCH" >"$TMP_REQ" || true
pip_install "安装 torch" "$TORCH_INDEXES" -r "$TMP_REQ"

pip_install "安装其余依赖" "$PYPI_INDEXES" -r "$REQ_MAIN"

say "依赖装完，用时 $(( $(date +%s) - START )) 秒"

# ---------------------------------------------------------------- 检查 torch

say "检查 torch 能不能用"
TORCH_INFO="$("$PY" -c 'import torch;print(torch.__version__);print(torch.cuda.is_available())' 2>&1)" || {
    echo "[stop] torch 装上了但 import 失败。原始输出：" >&2
    echo "$TORCH_INFO" >&2
    stop "环境不可用。"
}
TORCH_VERSION="$(printf '%s\n' "$TORCH_INFO" | head -n1)"
CUDA_OK="$(printf '%s\n' "$TORCH_INFO" | sed -n 2p)"
say "torch $TORCH_VERSION，CUDA 可用：$CUDA_OK"
[ "$CUDA_OK" = "True" ] || stop "torch 装上了但看不到 CUDA。请检查 NVIDIA 驱动（nvidia-smi 能跑吗）和显卡是否被占用。"

# ---------------------------------------------------------------- 模型

if [ "$SKIP_MODELS" = "1" ]; then
    note "按要求跳过模型下载。"
else
    MODEL_LOG="$VENV/fetch_models.log"
    ARGS=()
    if [ -n "$LANGS" ]; then ARGS=(--lang "$LANGS"); else ARGS=(--asr-only); fi
    say "下载模型（${ARGS[*]}）"
    # 镜像直连比绕本机代理快很多（实测约 11 MB/s vs 几 KB/s），
    # 所以把模型站加进 NO_PROXY。
    NO_PROXY="${NO_PROXY:+$NO_PROXY,}hf-mirror.com,cas-bridge.xethub.hf.co"
    no_proxy="$NO_PROXY"
    export NO_PROXY no_proxy
    ok=0
    for endpoint in "https://hf-mirror.com" ""; do
        if [ -n "$endpoint" ]; then
            "$PY" "$ROOT/scripts/fetch_models.py" "${ARGS[@]}" --endpoint "$endpoint" >>"$MODEL_LOG" 2>&1 && ok=1
        else
            "$PY" "$ROOT/scripts/fetch_models.py" "${ARGS[@]}" >>"$MODEL_LOG" 2>&1 && ok=1
        fi
        [ "$ok" = "1" ] && break
        note "从 ${endpoint:-官方源} 下载失败，换下一个源再试。"
    done
    if [ "$ok" != "1" ]; then
        echo "[stop] 模型下载失败。原始输出最后 30 行：" >&2
        tail -n 30 "$MODEL_LOG" >&2
        stop "模型下载失败。"
    fi
    grep -E '^\[(get |skip|ok |warn)' "$MODEL_LOG" || true
fi

# ---------------------------------------------------------------- 收尾

venv_size=$(du -sm "$VENV" 2>/dev/null | cut -f1 || echo 0)
model_size=$(du -sm "$ROOT/asr/models" 2>/dev/null | cut -f1 || echo 0)
say "装完了"
echo "[ok] 虚拟环境 $((venv_size / 1024)).$(printf '%02d' $(( (venv_size % 1024) * 10 / 1024 ))) GB；模型 $((model_size / 1024)).$(printf '%02d' $(( (model_size % 1024) * 10 / 1024 ))) GB"
[ -n "$LANGS" ] || note "对齐模型还没下 —— 识别出语种之后会自动只补那一份（约 0.35–1.2 GB）。"
echo "[ok] 下一步：python3 scripts/run.py \"<视频路径>\""
