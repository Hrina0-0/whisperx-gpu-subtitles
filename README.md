# 字幕工具箱

> **English version: [README.en.md](README.en.md)**（本页是中文原文）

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
- 仓库里**只有代码和文档**：没有虚拟环境、没有模型。解压后跑一次 `scripts/setup_env.ps1`（Linux / macOS 用 `scripts/setup_env.sh`）就会把环境和识别模型装上

## 空间占用（先算清楚再下载）

仓库本体很小（64 个文件，解压后约 6 MB，压缩包约 5 MB）。**真正占地方的是环境和模型**，
下面都是实测数字（1 GB = 1024 MB）：

| 项目 | 体积 | 说明 |
|---|---|---|
| 仓库本体（解压后） | 约 6 MB | 只有代码和文档 |
| 虚拟环境 `asr/.venv/` | 约 8.0 GB | torch 2.8 + cu128 占大头，装一次就够；其中 `torch/lib/*.lib`（23 个）和 `torch/include` 约 2.7 GB 只给 C++ 扩展编译用，运行用不到，磁盘紧张可以删 |
| 识别模型 `large-v3-turbo` | 约 1.5 GB | **必下**，一份多语言通用 |
| 对齐模型 · 英语 | 约 0.35 GB | 词级时间戳用，按语种各一份 |
| 对齐模型 · 日语 / 中文 / 韩语 | 各约 1.2 GB | 同上；用不到的语言不用下 |
| 随仓库的 `asr/models/silero-vad/` | 约 5.6 MB | 已经在仓库里，不用下 |

**按你的需求算合计**（环境 + 模型）：

| 你想做什么 | 要装 / 要下什么 | 合计 |
|---|---|---|
| 先把环境装好，模型以后再说 | venv | **约 8.0 GB** |
| 只要粗略文本（跑的时候加 `--no-align`） | venv + 识别模型 | **约 9.5 GB** |
| 一种语言 · 英语 | venv + 识别 + en | **约 9.9 GB** |
| 一种语言 · 日 / 中 / 韩 | venv + 识别 + 该语种 | **约 10.7 GB** |
| 两种语言 · 英语 + 日/中/韩之一 | venv + 识别 + 两份对齐 | **约 11.1 GB** |
| 四种语言全下（ja + zh + en + ko） | venv + 识别 + 四份对齐 | **约 13.5 GB** |

跑起来之后还会多出一点，都很小，不用提前规划：

- `*.asr.json` 识别缓存：每支视频几十 KB 到几百 KB（90 秒样本实测 20 KB）。
- `asr_cache_*/`：只有你用 `--dump-asr-dir` 存缓存时才有，量级同上。
- **一个坑**：对齐模型如果没先用 `scripts/fetch_models.py` 落盘，`asr/aligner.py` 会自动下载一份到
  `asr/models/hf_cache/`，等于同一份模型占两次（多 0.35–1.2 GB）。所以先下模型再跑。
- 装依赖期间 pip 会把 wheel 先缓存下来（按提示词走镜像时都带 `--no-cache-dir`，本来就不写缓存）。
  `pip cache purge` 清的是**全机共享**的 pip 缓存，会连带清掉你其它项目的缓存，磁盘不紧张就别跑。

下一节「配置建议」里给的「空闲磁盘 ≥ 25GB」就是这么来的：四种语言全下约 13.5 GB，
加上装 torch 时的临时占用（wheel 约 3.5 GB）峰值约 17 GB，再留出缓存和日常余量；只装一种语言就宽松得多。

## 让 AI 助手替你装（推荐）

这个项目是命令行工具。如果你不想自己敲命令，**把下面这一整段复制发给你的 AI 助手**
（MiniMax Code、Claude Code、Cursor、Codex 等只要能跑终端的都行）。
它只会问你两件事：装在哪个目录、要处理哪个视频，别的都不问。
装环境和下模型之前，它会先告诉你大概占多少空间、要花多久，然后直接开工（不会等你点头）；
装环境、下模型它会优先走国内镜像（官方源慢到几乎不可用），镜像连不上才退回官方源；
语种它自己从你的视频里探出来，然后只补下对应的那一份对齐模型；
具体步骤它会照仓库里的 [`WORKFLOW.md`](WORKFLOW.md)（流程使用说明书）做，全程静默，
跑完验收过才一次性把结果告诉你。中间不会弹任何窗口。
实在跑不了，它会把卡在哪一步、缺什么、报错的原文告诉你。
同一份内容也存成了 [`PROMPT.md`](PROMPT.md)，方便你直接把文件丢给 AI 助手。

```text
请你帮我在这台电脑上装好并跑通这个字幕工具：https://github.com/Hrina0-0/whisperx-gpu-subtitles
它是一个命令行工具：把有人说话的视频识别成带词级时间戳的 SRT 字幕。

我不懂命令行，所以请你全程自己动手，不要把一长串命令甩给我。
这次我只想回答你两件事：装在哪个目录、要处理哪个视频。别的都不要问我。
实在跑不了，就把卡在哪一步、缺什么、报错的原文告诉我。
具体步骤参考仓库里的 WORKFLOW.md（流程使用说明书）
```

仓库根目录的 [`WORKFLOW.md`](WORKFLOW.md) 是给 AI 助手的执行说明，很短，只写需要它判断的事；
具体怎么做都写进了代码：`scripts/setup_env.ps1` 装环境，`scripts/run.ps1` 处理视频并自动验收。
[`AGENTS.md`](AGENTS.md) 是给**在这份仓库里改代码**的 AI 助手看的：时间轴原理、参数表、显存对策、验收判据。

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
| 跨平台 | Windows / macOS / Linux 完整 | `asr/` 核心跨平台，`sub.ps1` / `cleanup.ps1` / `scripts/setup_env.ps1` / `scripts/run.ps1` 仅 Windows；Linux / macOS 用 `scripts/setup_env.sh` + `python3 scripts/run.py` |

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
# PowerShell，在仓库根目录
.\scripts\setup_env.ps1                 # 建 asr\.venv + 装依赖 + 下识别模型
.\scripts\setup_env.ps1 -Lang ja,ko     # 连 ja、ko 的对齐模型一起下
.\scripts\setup_env.ps1 -SkipModels     # 先只装环境
.\scripts\setup_env.ps1 -Official       # 官方源优先（默认镜像优先、官方源兜底）
```

Linux / macOS：

```bash
bash scripts/setup_env.sh
```

脚本自己会做这些：找 Python 3.13（找不到就停下来说清楚）→ 预检显卡和磁盘（空闲不足 25GB 就停下）→
建 `asr\.venv` → 装 `requirements-torch.txt`（torch cu128）和 `requirements.txt` → 检查 torch 能不能看到 CUDA →
下识别模型。
默认**先走国内镜像**（PyTorch 南京大学、PyPI 阿里云、模型 hf-mirror），镜像失败自动换官方源；
`-Official` 可以反过来。默认**只下识别模型**（约 1.5 GB）；对齐模型等 `scripts/run.ps1` 识别出语种后再补那一份。
换源不用改仓库里的文件 —— `requirements-torch.txt` 里那行 `--index-url` 会覆盖命令行的 `--index-url`，
脚本会先把它去掉再命令行传源。

装完直接处理视频：

```powershell
.\scripts\run.ps1 "D:\你的视频.mp4"
```

`run.ps1` 会自己探语种、补那一份对齐模型、处理视频、跑验收、打印一段 `[report]`（字幕路径、语种、条数、
耗时、显存峰值、自检结论、抽查 3 条字幕）。把那一段原样念给用户就行。

不想用脚本就手动来（`asr/` 核心是跨平台的，Linux / macOS 同样适用）：

```bash
python3.13 -m venv asr/.venv
asr/.venv/bin/python -m pip install -r requirements-torch.txt
asr/.venv/bin/python -m pip install -r requirements.txt
asr/.venv/bin/python scripts/fetch_models.py --lang ja,zh,en,ko
```

作者测过的配置：Windows 10/11、Python 3.13、CUDA 12.8、8GB 显存的 NVIDIA 显卡（选型建议见下一节）。
依赖版本按这个环境钉死，其中 `numpy 2.5.2` / `pandas 3.1.0` / `opencv-python 5.0.0.93`
都比较新；换 Python 小版本装不上时，先放宽 `requirements.txt` 里对应的那一行。

不想自己敲命令，或者 `.ps1` 在你的系统上跑不通（Linux / macOS）：把上一节那段提示词
（或 [`PROMPT.md`](PROMPT.md)）整段发给 AI 助手——
它把上面这些步骤写成了「先探测、再决定、最后验收」，不依赖 Windows。

## 配置建议与运行时占用

| 项目 | 建议 | 说明 |
|---|---|---|
| 显卡 | NVIDIA，显存 ≥ 8GB，CUDA 12.x | 识别和对齐都在 GPU 上跑。`scripts/run.ps1` 默认走**两趟跑法**（先 `--no-align` 只识别，再 `--use-asr-dir` 只对齐），8GB 的卡上实测整卡峰值约 3.1GB、一趟也能跑通。显存更小：把对齐放到 CPU（实测 13 分钟都没跑完，只当最后手段）。`--align-batch-seconds` 在默认 `--align-batch 1` 下是空操作，调它不会降显存 |
| 内存 | 建议 16GB 以上 | 更低的配置没有测过 |
| 磁盘 | 空闲 ≥ 25GB | venv 约 8.0GB、识别模型约 1.5GB、每种语言的对齐模型 0.35–1.2GB；四种语言全下合计约 13.5GB，明细见上面的「空间占用」 |
| 系统 | Windows 10 / 11 | `asr/` 核心跨平台，但 `asr/sub.ps1`、`cleanup.ps1`、`scripts/setup_env.ps1`、`scripts/run.ps1` 只在 Windows 能跑；Linux / macOS 用 `scripts/setup_env.sh` 和 `python3 scripts/run.py` |
| Python | 3.13（实测） | 3.11 / 3.12 没有测过；装不上就放宽 `requirements.txt` 里对应那一行 |

运行时占用（数字来自作者在 8GB 显存档机器上的自测，换硬件会变，仅供参考）：

- **显存**：对齐阶段最容易把显存吃满 —— 对齐窗口长度各不相同，PyTorch 的缓存块会为每种尺寸各留一块，只涨不跌。
  代码里两道防线：对齐前把识别模型从显存放掉（`[mem] 识别模型已从显存释放…`），
  以及缓存块比基线多涨超过 300 MiB 就立刻还给驱动（原来每 8 个窗口才清一次，太晚）。
  实测一支 25 分钟视频：一趟 215.9 秒、整卡峰值 3,121 MiB（改之前同一支视频一趟会顶到 7.7GB，
  触发显存换页，11 分钟以上没有 SRT）。
  显存数字是**整卡口径**（`nvidia-smi` 报的是整张卡已用显存，含系统桌面和其它程序），
  同一台机器不同时刻能差好几百 MiB —— `run.ps1` 的 `[report]` 会同时给出峰值和起点基线。
  `--align-batch-seconds` 只在 `--align-batch` 大于 1 时才有意义，而批量前向会踩 cuDNN 的形状病态
  （单条 0.03 秒、4 条一批 18 秒），所以默认就是 1，调它没用。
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
- `asr/sub.ps1`、`cleanup.ps1`、`scripts/setup_env.ps1`、`scripts/run.ps1` 只在 Windows 能跑；
  Linux / macOS 用 `scripts/setup_env.sh` 和 `python3 scripts/run.py`。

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
| 长视频用两趟跑法 | 8GB 的卡跑较长视频时走两趟：先 `--no-align` 识别、再 `--use-asr-dir` 对齐（第二趟必须显式传 `--lang`）。`scripts/run.ps1` 默认就是这么跑的，对齐失败时不用重跑识别 |
| 不要靠调对齐分批省显存 | `--align-batch-seconds`（默认不设，内部按 16）在默认 `--align-batch 1` 下是空操作，调它不会降显存；真要省显存就改两趟跑法或 `--align-device cpu`。批量前向会踩 cuDNN 的形状病态（单条 0.03 秒、4 条一批 18 秒），所以 `--align-batch` 保持 1 |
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
│   ├── setup_env.ps1         建 venv + 装依赖 + 下模型（Windows）
│   ├── setup_env.sh          同上（Linux / macOS）
│   ├── run.py                处理视频 + 自检 + 汇报（只用标准库）
│   ├── run.ps1               run.py 的 Windows 包装
│   ├── fetch_models.py       按需下载模型
│   └── sync_from_work.py     从工作目录同步白名单文件到本仓库
├── test/                     开发期用的探针与对比脚本（只有 *.py）
├── cleanup.ps1               缓存清理
├── AGENTS.md                 给「在这份仓库里改代码」的 AI 助手看的（原理、参数表、显存对策）
├── PROMPT.md                 一键提示词：复制给 AI 助手（装好并跑通，细节让它看 WORKFLOW.md）
├── WORKFLOW.md               给 AI 助手的执行说明（很短：要判断的事 + 三条命令）
├── requirements.txt          钉死的依赖版本
├── requirements-torch.txt    torch（cu128 专用 index）
├── THIRD_PARTY_NOTICES.md    依赖与模型许可
├── LICENSE
├── README.md                 中文 README（本文件）
└── README.en.md              英文版 README
```

> 历史上的 `ocr/`（PP-OCR 硬字幕识别）与 `tools/`（硬字幕检测 + Gemini 翻译）都已移除：
> 前者实测效果不佳，后者依赖作者本机的 Chrome 与 Gemini 界面。仓库现在只做语音字幕。
