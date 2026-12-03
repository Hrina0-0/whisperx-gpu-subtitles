# 字幕工具箱

从**音频**里识别说话内容，产出带词级时间戳的 SRT 字幕。

| | [`asr/`](asr/README.md) |
|---|---|
| 干什么 | 从**音频**里识别说话内容 |
| 适用 | 有人说话的视频 |
| 引擎 | ctranslate2 + wav2vec2 |
| 环境 | `asr/.venv`（torch 2.8 + cu128） |
| 模型 | `asr/models/`（不在仓库里，按需下载，见下文） |

模型和环境都只在 `asr/` 里；仓库不含任何翻译或硬字幕检测工具。

## 下载

- **Releases（推荐）**：<https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest> → 页面下方 `Source code (zip)`，解压到任意目录即可
- 或者 `git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git`
- 仓库里**只有代码和文档**：没有虚拟环境、没有模型。解压后要跑一次 `scripts/setup_env.ps1`（或 `scripts/fetch_models.py`）才会把环境和模型装上

## 空间占用（先算清楚再下载）

仓库本体很小（63 个文件，解压后约 6 MB，压缩包约 5 MB）。**真正占地方的是环境和模型**，
下面都是实测数字（1 GB = 1024 MB）：

| 项目 | 体积 | 说明 |
|---|---|---|
| 仓库本体（解压后） | 约 6 MB | 只有代码和文档 |
| 虚拟环境 `asr/.venv/` | 约 5.4 GB | torch 2.8 + cu128 占大头，装一次就够 |
| 识别模型 `large-v3-turbo` | 约 1.5 GB | **必下**，一份多语言通用 |
| 对齐模型 · 英语 | 约 0.35 GB | 词级时间戳用，按语种各一份 |
| 对齐模型 · 日语 / 中文 / 韩语 | 各约 1.2 GB | 同上；用不到的语言不用下 |
| 随仓库的 `asr/models/silero-vad/` | 约 5.6 MB | 已经在仓库里，不用下 |

**按你的需求算合计**（环境 + 模型）：

| 你想做什么 | 要装 / 要下什么 | 合计 |
|---|---|---|
| 先把环境装好，模型以后再说 | venv | **约 5.4 GB** |
| 只要粗略文本（跑的时候加 `--no-align`） | venv + 识别模型 | **约 6.9 GB** |
| 一种语言 · 英语 | venv + 识别 + en | **约 7.3 GB** |
| 一种语言 · 日 / 中 / 韩 | venv + 识别 + 该语种 | **约 8.1 GB** |
| 两种语言 · 英语 + 日/中/韩之一 | venv + 识别 + 两份对齐 | **约 8.5 GB** |
| 四种语言全下（ja + zh + en + ko） | venv + 识别 + 四份对齐 | **约 10.8 GB** |

跑起来之后还会多出一点，都很小，不用提前规划：

- `*.asr.json` 识别缓存：每支视频几十 KB 到几百 KB（90 秒样本实测 20 KB）。
- `asr_cache_*/`：只有你用 `--dump-asr-dir` 存缓存时才有，量级同上。
- **一个坑**：对齐模型如果没先用 `scripts/fetch_models.py` 落盘，`asr/aligner.py` 会自动下载一份到
  `asr/models/hf_cache/`，等于同一份模型占两次（多 0.35–1.2 GB）。所以先下模型再跑。
- 装依赖期间 pip 会把 wheel 先缓存下来，装完可以 `pip cache purge` 清掉。

下一节「配置建议」里给的「空闲磁盘 ≥ 20GB」就是这么来的：四种语言全下约 10.8 GB，
再留出安装时的临时占用和缓存余量。

## 让 AI 助手替你装（推荐）

这个项目是命令行工具。如果你不想自己敲命令，**把下面这段话直接发给你的 AI 助手**
（MiniMax Code、Claude Code、Cursor、Codex 等只要能跑终端的都行），
它会自己下载、装环境、下模型、跑通第一支视频，再把结果和抽查情况告诉你：

```text
请帮我把 https://github.com/Hrina0-0/whisperx-gpu-subtitles 下载到这台电脑上并装好，
全程按仓库根目录的 AGENTS.md 做（那份文档就是写给 AI 助手看的）。
装完用我下面给的视频跑一支字幕，把 SRT 的完整路径、识别出的语种、条数，
以及你抽查的几条字幕时间点告诉我。一次只跑一个任务，不要并行。
我的视频路径是：<在这里写你的视频完整路径>
```

仓库根目录的 [`AGENTS.md`](AGENTS.md) 就是给 AI 助手看的操作手册：先查环境、再装、跑通一支并验证、
常见报错怎么处理、以及哪些事不要做（不要并行、不要提交模型和虚拟环境、不要覆盖用户自己的字幕文件）。

只想让 AI 装环境、或只想让它按需下模型，仓库里另有两份**可以整份复制**给 AI 的提示词
（写成提示词而不是只给脚本，是为了让 AI 先看清你这台机器的实际情况再动手，而不是照抄别人的环境）：

| 把这个文件的全文复制给 AI | 它会做什么 |
|---|---|
| [`PROMPT_INSTALL.md`](PROMPT_INSTALL.md) | 探测系统 / Python / 显卡 / 磁盘，建 `asr/.venv`、按顺序装依赖、验收能不能用 |
| [`PROMPT_MODELS.md`](PROMPT_MODELS.md) | 先问语种、要不要词级时间戳、磁盘够不够，再只下用得到的模型 |

## 定位

1. **时间轴锚在 VAD 的发声点上，不锚在 Whisper 的注意力时间戳上。** 长静音之后重新起句，字幕最大滞后从 +4.61s 降到 +0.24s（自测，数字见下文）。
2. **识别一次，排版无限次；改字不动时间戳。** 识别结果可以缓存成 `*.asr.json`，改断句宽度、改行数不必重跑 GPU；词级修正只换文字，时间戳一个不动。
3. **它是 Subtitle Edit 的上游，不是替代品。** 产出的 SRT 拖进 Subtitle Edit 就能继续精修、翻译、导出。

## 与 Subtitle Edit 的关系

[Subtitle Edit](https://github.com/SubtitleEdit/subtitleedit)（MIT）5.x 已经是带 AI 转写的大工具箱，
它的 Speech to text 里也内置了 WhisperX 引擎（Faster-Whisper + wav2vec2 词级对齐）。
所以「能做词级对齐」不是本项目的差异点，差异在这几处：

| 维度 | Subtitle Edit 5.x | 本项目 |
|---|---|---|
| 定位 | 编辑器 + 格式瑞士军刀 | 无人值守的出片生产线 |
| 语音识别 | 有，GUI 菜单（Whisper.cpp / cuBLAS / Vulkan / Faster Whisper XXL / CTranslate2 / Const-me / OpenAI Whisper / WhisperX 等） | 有，纯命令行 |
| 命令行无人值守 | `seconv` 是转换器（380+ 格式、OCR、翻译、offset / fps / fix-common-errors 等），能力清单里没有语音识别；语音识别入口是 GUI 菜单 | 丢一个清单进后台，跑完收 SRT |
| 批量 | Batch mode（GUI 一次多文件，结果存视频旁） | 串行清单 + `--skip-existing` 断点续跑 + CPU / GPU 限速 |
| 时间轴 | 引擎自带时间戳 + 通用后处理（用波形峰值调时间；质量报告标重叠 / 非语音行 / 重复行 / 稀疏文本） | 时间轴锚在 VAD 上，漂移自检（把「漂移」和「这段本来就没识别出字」分开报） |
| 断句排版 | Merge short lines / Split long lines / Auto-balance / Beautify time codes / CPS 列（基于文本与时间码） | 在词级时间戳上按语种做（汉字词不从中间切、碎片按助词决定并入方向、说话时不断档） |
| 人工精修 | 强：波形可视化、书签、Multiple Replace 规则可存盘 | 无界面；靠独立引擎交叉取证 + 词级规则表（时间戳零移动）+ 缓存 diff 回归 |
| 格式 / OCR / 翻译 | 380+ 格式、多种 OCR 引擎、多种翻译后端 | 只有 srt / vtt / txt / tsv / json / aud，无 OCR、无翻译 |
| 跨平台 | Windows / macOS / Linux 完整 | `asr/` 核心跨平台，`sub.ps1` / `cleanup.ps1` / `scripts/setup_env.ps1` 仅 Windows |

注：Subtitle Edit 内置的 WhisperX 是 CPU-only 打包版（`asr/README.md` 开头记了实测现象：加 `--device cuda` 会在 VAD 阶段报 `Torch not compiled with CUDA enabled`）；本项目用同一套 WhisperX 代码 + CUDA 版 torch 直接跑显卡。

结论：两者不是替代关系。本项目负责「把时间轴做对并批量出片」，Subtitle Edit 负责「人工精修、翻译、格式转换」。

「Subtitle Edit 治不治长静音漂移」这一条，依据的是它公开文档里的后处理清单（未见针对长静音重锚的机制），不是官方明文否认。

依据（2026-12 查阅）：[Speech to Text 文档](https://niksedk.github.io/subtitleedit-avalonia/features/speech-to-text.html)、
[seconv 命令行文档](http://subtitleedit.github.io/subtitleedit/reference/command-line.html)、
[GitHub 仓库](https://github.com/SubtitleEdit/subtitleedit)。

---

## 安装

仓库里只有代码和文档：**没有虚拟环境、没有模型**（`asr/models/silero-vad` 除外）。

```powershell
# PowerShell 7，在仓库根目录
.\scripts\setup_env.ps1                 # 建 asr\.venv + 装依赖 + 下载模型
.\scripts\setup_env.ps1 -Lang ja,ko     # 只下指定语言的对齐模型
.\scripts\setup_env.ps1 -SkipModels     # 先只装环境
```

它做四件事：`python -m venv asr\.venv` → 装 `requirements-torch.txt`（torch cu128）
→ 装 `requirements.txt`（其余钉死版本）→ 跑 `scripts/fetch_models.py`。

不想用脚本就手动来（`asr/` 核心是跨平台的，Linux / macOS 同样适用）：

```bash
python -m venv asr/.venv
asr/.venv/bin/python -m pip install -r requirements-torch.txt
asr/.venv/bin/python -m pip install -r requirements.txt
asr/.venv/bin/python scripts/fetch_models.py --lang ja,zh,en,ko
```

作者测过的配置：Windows 10/11、Python 3.13、CUDA 12.8、8GB 显存的 NVIDIA 显卡（选型建议见下一节）。
依赖版本按这个环境钉死，其中 `numpy 2.5.2` / `pandas 3.1.0` / `opencv-python 5.0.0.93`
都比较新；换 Python 小版本装不上时，先放宽 `requirements.txt` 里对应的那一行。

不想自己敲命令，或者 `.ps1` 在你的系统上跑不通（Linux / macOS）：让 AI 助手照
[`PROMPT_INSTALL.md`](PROMPT_INSTALL.md) 和 [`PROMPT_MODELS.md`](PROMPT_MODELS.md) 做——
那两份提示词把上面这些步骤写成了「先探测、再决定、最后验收」，不依赖 Windows。

## 配置建议与运行时占用

| 项目 | 建议 | 说明 |
|---|---|---|
| 显卡 | NVIDIA，显存 ≥ 8GB，CUDA 12.x | 识别和对齐都在 GPU 上跑。显存更小：把 `--align-batch-seconds` 从 10 调到 5，或用 `--align-device cpu` 把对齐放到 CPU（慢很多） |
| 内存 | 建议 16GB 以上 | 更低的配置没有测过 |
| 磁盘 | 空闲 ≥ 20GB | venv 约 5.4GB、识别模型约 1.5GB、每种语言的对齐模型 0.35–1.2GB；四种语言全下合计约 10.8GB，明细见上面的「空间占用」 |
| 系统 | Windows 10 / 11 | `asr/` 核心跨平台，但 `asr/sub.ps1`、`cleanup.ps1`、`scripts/setup_env.ps1` 只在 Windows 能跑；Linux / macOS 要手动建 venv 并直接调 `asr/transcribe.py` |
| Python | 3.13（实测） | 3.11 / 3.12 没有测过；装不上就放宽 `requirements.txt` 里对应那一行 |

运行时占用（数字来自作者在 8GB 显存档机器上的自测，换硬件会变，仅供参考）：

- **显存**：识别和对齐都吃显存。对齐按音频总秒数分批（`--align-batch-seconds`，建议 10）；
  wav2vec2-large 的注意力是 O(T²)，一批塞 40 秒音频会吃到 7–8GB，8GB 的卡直接 OOM。
  代码每处理几个窗口就把显存缓存块还给驱动，稳在 1–2GB。
- **CPU**：`--cpu-threads 4`（默认就是 4）封顶线程数，同时设 `OMP_NUM_THREADS` / `MKL_NUM_THREADS`；
  再加 `--priority below`（默认也是 below）降进程优先级，不会抢你正在用的程序。
- **GPU 占空**：`--gpu-duty 0.7` 每干完一块歇一会儿，把显卡余量留给同时在跑的程序；默认 `1.0` 是不限速。
- **磁盘 IO**：只有首次加载模型时读盘重，之后主要是写 SRT 和 `*.asr.json` 缓存。
- **一次只跑一个**：批量走 `asr/batch_run.py` 串行，不要开多个进程。

## 模型按需下载

| 目录 | 内容 | 体积 |
|---|---|---|
| `asr/models/large-v3-turbo/` | Whisper large-v3-turbo（CT2 格式），识别用 | 约 1.5 GB |
| `asr/models/<模型名>/` | 该语言的 wav2vec2 CTC 对齐模型，一张 0.35–1.19 GB | 按 `--lang` |
| `asr/models/silero-vad/` | VAD 快路径，**随仓库发布**（vendored） | 5.7 MB |

- 识别模型目录名**固定**为 `large-v3-turbo`：`asr/transcribe.py` 找不到就直接报错退出，不会自动下载。
- 对齐模型相反：本地缺了会走 HuggingFace 自动下载（落在 `asr/models/hf_cache/`），慢且不可控，所以建议先用 `fetch_models.py` 落盘。
- `python scripts/fetch_models.py --list` 先看要下什么；`--endpoint https://hf-mirror.com` 换镜像；`--force` 重下。
- 对齐模型的目录名取自 `asr/aligner.py` 里 `DEFAULT_ALIGN_MODEL_NAMES` 的仓库名；`en` 是 torchaudio 的 `WAV2VEC2_ASR_BASE_960H`，脚本会自动换成 `facebook/wav2vec2-base-960h` 去下载。
- 脚本只下**真正会被加载的文件**：训练残留（`optimizer.pt` 等）、Flax / TensorFlow 权重、
  以及和 `model.safetensors` 重复的 `pytorch_model.bin` 都跳过。
  默认四种语言的**模型**下载量（不含 venv）因此从约 12.0 GB 降到约 5.4 GB（省约 6.6 GB）。
  精简后的文件集实测可用：英语对齐模型下 360 MB 之后，`asr/aligner.py` 能正常找到并加载它。

## 平台限制

- `asr/` 核心跨平台：进程优先级在 Windows 走 `SetPriorityClass`、其它系统走 `os.nice`；ffmpeg 由 `imageio_ffmpeg` 注入 PATH。
- `asr/sub.ps1`、`cleanup.ps1`、`scripts/setup_env.ps1` 只在 Windows 能跑。

## 仓库里没有什么

- 虚拟环境 `asr/.venv/`、模型 `asr/models/`（vendored silero-vad 除外）、HF 缓存 `asr/models/hf_cache/`
- ASR 缓存 `asr_cache_*/`、调试与取证产物 `debug/`、临时音频 `tmp_audio/`
- `tools/`（硬字幕检测 + Gemini 翻译工具链）——依赖作者本机的 Chrome 与 Gemini 界面，已不再使用，不随仓库发布
- `test/` 只发布 `*.py` 探针脚本，不含基线数据（mp4 / png / srt / json）；`test/verify_batch.py` 依赖 `tools/validate_srt.py`，因此也不发布
- 任何日志

## 许可

本仓库代码以 MIT 发布，见 [`LICENSE`](LICENSE)。依赖与模型的许可逐个核过，见
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)；模型不随仓库分发。

---

## 运行约定：默认串行

**任务里没有明说「可以并行」，就一律串行跑。**

这台机器平时还要干别的活，字幕任务不能把 CPU、显存、磁盘 IO 占满。

| 约定 | 具体做法 |
|---|---|
| 一次只跑一个识别任务 | 批量用 `asr/batch_run.py` 串行跑，别开多个进程 |
| 线程数封顶 | `--cpu-threads 4`，并设 `OMP_NUM_THREADS` / `MKL_NUM_THREADS` |
| 进程降优先级 | `--priority below`（`BELOW_NORMAL_PRIORITY_CLASS`） |
| GPU 占空率封顶 | `--gpu-duty 0.7`：每干完一块歇一会儿，把显卡余量留给用户同时在跑的程序 |
| 对齐分批调小 | `--align-batch-seconds 10`（默认 16）。wav2vec2-large 的注意力是 O(T²)，一批塞 40 秒音频会把 8GB 显存撑爆；机器上同时开着别的吃显存的程序时更紧，每批都 OOM 再拆两半重试，对齐能从 48 秒拖成 10 分钟 |
| 长任务期间不做别的重活 | 诊断、抽帧、对照实验都等主任务跑完再做 |

> 踩过的坑：跑批量的时候顺手起了一个"对照实验"的 CPU 识别进程，
> 把用户的机器抢了。对照实验一律排在主任务后面。

---

## asr/ —— 语音字幕

```powershell
cd <仓库根>\asr
.\sub.ps1 "D:\你的视频.mp4"
```

产出一个 SRT，拖进 Subtitle Edit 就能用。

识别模型（large-v3-turbo）一份多语言通用，**对齐模型按语言各一份**
（CTC 词表本身就是一张语言表）：`asr/aligner.py` 的 `DEFAULT_ALIGN_MODEL_NAMES`
列了 24 种语言，用 `scripts/fetch_models.py --lang` 按需下载。
断句宽度和阅读速度也跟着语种走：日/中 25 字 × 1 行，英语 42 字 × 2 行。

它解决过的核心问题：**长静音之后的重新起句，字幕会比人声晚好几秒**。
根因是强制对齐器把窗口首词钉在窗口起点，表达不了窗口内的长静音。
现在的做法是整条时间轴只认 VAD 语音区间，识别块在静音 ≥0.8s 处断开，
块起点锚定发声点。

自测（11 分 11 秒日语视频，17 处长静音）：

| | 旧流程 | 新流程 |
|---|---|---|
| 重新起句最大滞后 | +4.61s | **+0.24s** |
| 滞后 > 1s 的点 | 多个 | **0 / 17** |

顺带也比原来的流程快 1.4~1.6 倍。详细说明见 [`asr/README.md`](asr/README.md)。

> **性能数据均为作者自测**：单台 Windows 10/11 机器 + 8GB 显存档的 NVIDIA 显卡，样本是日 / 韩 / 中 / 英的教程、解说类视频。
> 没有第三方复现；换硬件、换语种、换成影视对话这类多人交叠、背景音乐重的素材，结果会不一样。

---

## 目录

```
whisperx-gpu/
├── asr/                      语音字幕
│   ├── .venv/                torch + ctranslate2 + whisperx（不随仓库）
│   ├── models/               large-v3-turbo + 各语言对齐模型（不随仓库）
│   │   └── silero-vad/       VAD 快路径（随仓库，vendored）
│   ├── transcribe.py         主程序
│   ├── timeline.py           时间轴
│   ├── aligner.py            批量 CTC 对齐（自研，替代 whisperx.align）
│   ├── vad.py                VAD 后端
│   ├── subtitle_writer.py    断句与输出
│   ├── batch_run.py          批量串行入口
│   ├── sub.ps1               一键调用
│   └── README.md             详细文档
├── scripts/
│   ├── setup_env.ps1         建 venv + 装依赖 + 下模型
│   ├── fetch_models.py       按需下载模型
│   └── sync_from_work.py     从工作目录同步白名单文件到本仓库
├── test/                     开发期用的探针与对比脚本（只有 *.py）
├── cleanup.ps1               缓存清理
├── AGENTS.md                 给 AI 助手的操作手册（查环境、装、跑通、验证、别做什么）
├── PROMPT_INSTALL.md         可整份复制给 AI 的提示词：只装环境
├── PROMPT_MODELS.md          可整份复制给 AI 的提示词：按需下模型
├── requirements.txt          钉死的依赖版本
├── requirements-torch.txt    torch（cu128 专用 index）
├── THIRD_PARTY_NOTICES.md    依赖与模型许可
├── LICENSE
└── README.md
```

> 历史上的 `ocr/`（PP-OCR 硬字幕识别）与 `tools/`（硬字幕检测 + Gemini 翻译）都已移除：
> 前者实测效果不佳，后者依赖作者本机的 Chrome 与 Gemini 界面。仓库现在只做语音字幕。
