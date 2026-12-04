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
- 仓库里**只有代码和文档**：没有虚拟环境、没有模型。解压后要跑一次 `scripts/setup_env.ps1`（或 `scripts/fetch_models.py`）才会把环境和模型装上

## 空间占用（先算清楚再下载）

仓库本体很小（64 个文件，解压后约 6 MB，压缩包约 5 MB）。**真正占地方的是环境和模型**，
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

这个项目是命令行工具。如果你不想自己敲命令，**把下面这一整段复制发给你的 AI 助手**
（MiniMax Code、Claude Code、Cursor、Codex 等只要能跑终端的都行）。
它只会问你两件事：装在哪个目录、要处理哪个视频。环境和模型会先问你同不同意再装；
语种它自己从你的视频里探出来，然后只补下对应的那一份对齐模型；
真正开始处理之前它会先读仓库里的 [`WORKFLOW.md`](WORKFLOW.md)（流程使用说明书），全程静默，
跑完验收过才一次性把结果告诉你。中间不会弹任何窗口。
同一份内容也存成了 [`PROMPT.md`](PROMPT.md)，方便你直接把文件丢给 AI 助手。

```text
请你帮我在这台电脑上装好并跑通这个字幕工具：https://github.com/Hrina0-0/whisperx-gpu-subtitles
它是一个命令行工具：把有人说话的视频识别成带词级时间戳的 SRT 字幕。

我不懂命令行，所以请你全程自己动手，不要把一长串命令甩给我。
这次我只想回答你两件事：装在哪个目录、要处理哪个视频。别的都不要问我。
实在跑不了，就把卡在哪一步、缺什么、报错的原文告诉我。

### 流程（严格按顺序，不要跳步）

第 0 步 —— 现在什么都不要做
- 不要弹任何窗口、对话框、浏览器，不要打开任何图形界面。
- 不要下载任何东西：不要 clone、不要 pip install、不要下模型。
- 可以做只读探测（python --version、nvidia-smi、看磁盘还剩多少），但不要写任何文件。

第 1 步 —— 只问我一个问题：安装目录
- 问我：「你想把这个工具装在哪个目录？」（可以给我一个默认建议，比如 D:\whisperx-gpu-subtitles）
- 我回答之前，不要下载、不要安装、不要写文件。
- 不要放进系统临时目录。

第 2 步 —— 把仓库克隆到我说的目录
- git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git
  （没有 git 就用 Release 页面的 Source code (zip) 解压：
  https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest）
- 克隆完先读 <仓库根>/AGENTS.md —— 那是给你的完整操作手册（参数表、报错处理、验证脚本）。
- 再记住仓库根目录有一份 WORKFLOW.md（流程使用说明书）：
  **开始处理视频之前必须先读它**。处理阶段的硬性规则（只能用哪个入口、哪些参数不许动、
  验收判据、汇报必须包含什么）全在那份文件里。
- AGENTS.md 里「开工前先确认三件事」的**语种**和**目标文件**这次不用问我：
  语种自动识别（--lang auto），输出固定放在 <仓库根>\out\，不会碰我视频旁边的文件。
  其余细节仍然照 AGENTS.md 做。

第 3 步 —— 问我视频路径
- 问我：「要处理哪个视频？把完整路径给我（可以给多个）。」
- 路径不存在就告诉我，不要自己挑一个别的视频。
- 不要问我语种，也不要按视频标题猜语种 —— 语种由你从音频里探出来。
- 如果有两支视频文件名相同（放在不同目录），现在告诉我，我们先商量输出名，
  避免后面互相覆盖。

第 4 步 —— 问我同不同意安装（必须等我同意）
- 先只读探测：Python 版本、有没有 NVIDIA 显卡、磁盘还剩多少。
- 然后只问我这一句（数字按实际情况填）：
  「现在进行环境和模型安装，将大概占用 7.3–8.1 GB 空间
  （虚拟环境约 5.4 GB + 识别模型约 1.5 GB + 一份逐字（词）强制对齐模型约 0.35–1.2 GB），
  语音种类将自动识别。同意吗？」
- 同时告诉我磁盘还剩多少。
- 再顺便告诉我一句（不用我回答）：语种是从我的视频里探出来的，探出来是哪种语言就只下哪种的对齐模型；
  万一探不出来，会改成日/中/英/韩四份全下，最多再多约 2.7 GB。
- 我明确同意之前，不要装环境、不要下模型。

第 5 步 —— 装环境、识别模型，探出语种后只补那一份对齐模型（我同意之后）
5.1 只装环境，不下模型（约 5.4 GB）
- Windows（PowerShell 7）：在仓库根目录跑
  .\scripts\setup_env.ps1 -SkipModels
  它会建 asr\.venv 并装好依赖，-SkipModels 让它这一步不下载模型。
- 只有 Windows PowerShell 5.1，或者 Linux / macOS：.ps1 不能用，按 AGENTS.md 第 2 节「手动」装环境：
  python -m venv asr/.venv
  asr/.venv/bin/python -m pip install -r requirements-torch.txt
  asr/.venv/bin/python -m pip install -r requirements.txt

5.2 只下识别模型（约 1.5 GB）
- <仓库根>\asr\.venv\Scripts\python.exe scripts\fetch_models.py --asr-only
  （Linux / macOS：asr/.venv/bin/python scripts/fetch_models.py --asr-only）
- 下载很慢就加 --endpoint https://hf-mirror.com。

5.3 从第一支视频里探出语种（不要问我）
- 先找到 ffmpeg（它随环境装好了）：
  & "<仓库根>\asr\.venv\Scripts\python.exe" -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
- 从第一支视频的约 1/3 处切 60 秒音频（时长读 ffmpeg -i 打印的 Duration 行；读不出来就从 00:00:30 开始）：
  & "<上面找到的 ffmpeg.exe>" -ss <1/3 处的秒数> -t 60 -i "<第一支视频>" -vn -ac 1 -ar 16000 "<仓库根>\out\_probe\probe.wav"
- 用这一小段跑一次识别，只为读语种（必须带 --no-align，这时候对齐模型还没下）：
  & "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\asr\transcribe.py" "<仓库根>\out\_probe\probe.wav" --lang auto --no-align --out "<仓库根>\out\_probe"
- 读它打印的这一行：[asr] 自动识别语言：xx（0.xx）—— xx 就是语种。
- 这一步只是探语种，产出的字幕不是结果；探完把 <仓库根>\out\_probe\ 删掉（这是你自己刚建的目录）。
- 如果这一段没探出来（没识别出字，或报错），换 1/2 处、2/3 处再试，最多 3 次。
- 3 次都探不出来：改成四份对齐模型全下（scripts\fetch_models.py --lang ja,zh,en,ko，再多约 2.7 GB），
  不要问我，最后在汇报里说明。

5.4 只补那一份对齐模型（约 0.35–1.2 GB）
- <仓库根>\asr\.venv\Scripts\python.exe scripts\fetch_models.py --lang <探出的语种>
- 如果探出的语种不在 ja / zh / en / ko 里，fetch_models.py 会直接报错。
  这时不要下模型，告诉我「这支视频的语种没有内置的对齐模型」，后面按 WORKFLOW.md 第 5 节用 --no-align 出粗略字幕。

5.5 装完确认这几样都在
- asr/.venv
- asr/models/large-v3-turbo/model.bin（识别模型）
- asr/models/<对齐模型目录>/config.json（目录名用 scripts\fetch_models.py --list 查）
- asr/models/silero-vad/hubconf.py（VAD 随仓库发布，不用下）
- 装完可以 pip cache purge 清掉安装缓存。

第 6 步 —— 先读流程说明书，再静默处理（这一步不要问我任何问题）
- **先完整读一遍 <仓库根>/WORKFLOW.md**，然后照它执行。它是处理阶段的硬性规则，
  比这份提示词更细；和 AGENTS.md 的通用说明不冲突，处理阶段若有冲突以 WORKFLOW.md 为准。
- 按它第 3 节给的命令跑：把视频路径写进清单文件（UTF-8，每行一个完整路径，# 开头是注释），
  用 asr/batch_run.py 串行跑完，输出统一在 <仓库根>\out\。
- 一次只跑一个任务，不要并行；主任务在跑的时候不要起别的重活。
- 中途不要向我汇报进度，不要问我问题，不要弹窗。缺什么就自己照 AGENTS.md 和 WORKFLOW.md 处理。
- 某支视频失败：把报错原文记下来，继续跑下一支，最后一起告诉我。

第 7 步 —— 验收（跑完必做，不要只报「完成了」）
- 按 WORKFLOW.md 第 7 节跑 test\check_output.py 和 test\measure_restart_lag.py，
  **把两个脚本的完整输出原文贴给我**，并逐条对照它列的四条红线；踩到任何一条就不许说完成。
- 再抽查 3–5 条字幕：文本是不是这段视频里说的话、起止时间是否落在有人声的区间；
  时间码不能重叠、不能倒序、不能有 0 时长的条目。

第 8 步 —— 一次性汇报
- 按 WORKFLOW.md 第 8 节列的必含项汇报：每支视频的 SRT 路径、识别出的语种、条数；
  两个脚本的完整输出原文；「语音区间 N 段，字幕 M 条」那一行；抽查的 3 条字幕；
  实际耗时和显存占用；实际下了/补下了哪一份对齐模型；哪几支失败和报错原文；
  你没有验证的部分；以及在仓库根目录跑 git status --short 的输出。

### 我这台机器可能不满足（先告诉我，再动手）
- 没有 NVIDIA 显卡或驱动不正常：这个工具是为 CUDA 显卡写的。
  可以装 CPU 版试，但会慢到不实用，要我明确同意才装。
- 磁盘空闲不够 20GB：把缺多少告诉我，让我决定清盘还是换目录。
- Python 不是 3.13：先按 3.13 试；某个包版本装不上，就复制一份 requirements.txt 到临时目录放宽那一行，
  不要改仓库里的文件。
- 显存不够：先把 --align-batch-seconds 调到 5，还不行用 --align-device cpu，并先告诉我会明显变慢。

### 不要做这些
- 第 0–4 步之间不要下载任何东西、不要装任何东西、不要弹任何窗口。
- 不要问我语种（你自己探）、不要问我输出到哪里（固定 <仓库根>\out）、不要问我别的参数。
- 不要为了探语种把整支视频跑一遍 —— 只用切出来的 60 秒。
- 不要自己写识别脚本、不要自己拼 SRT、不要自己算时间码（原因和唯一入口见 WORKFLOW.md 第 1 节）。
- 不要改仓库里的任何文件；缺包就复制一份 requirements 到临时目录放宽那一行。
- 不要并行跑多个识别任务。
- 不要把 asr/.venv/、asr/models/、out/、asr_cache_*/、*.asr.json、日志提交进 git 或上传。
- 不要改 asr/models/large-v3-turbo/ 的目录名。
- 不要把我的真实路径、显卡型号、账号信息写进仓库文件或提交信息。
- 目标字幕已经存在且时间轴正常时不要重跑——重跑要重新过一遍显卡，很贵。
- 不要为了「顺手清理」删我机器上的东西；要删先问（你自己刚建的 out\_probe\ 除外）。
- 失败就把报错原文贴给我，不要悄悄重试很多遍。
```

仓库根目录的 [`AGENTS.md`](AGENTS.md) 是给 AI 助手看的完整操作手册：先查环境、再装、跑通一支并验证、
常见报错怎么处理、以及哪些事不要做（不要并行、不要提交模型和虚拟环境、不要覆盖用户自己的字幕文件）。
[`WORKFLOW.md`](WORKFLOW.md) 是处理阶段的流程说明书：只能走哪个入口、哪些参数不许动、验收的硬判据、
汇报必须包含什么。上面那段提示词会让它先读这两份，所以细节不用你管。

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

不想自己敲命令，或者 `.ps1` 在你的系统上跑不通（Linux / macOS）：把上一节那段提示词
（或 [`PROMPT.md`](PROMPT.md)）整段发给 AI 助手——
它把上面这些步骤写成了「先探测、再决定、最后验收」，不依赖 Windows。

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
├── PROMPT.md                 一键提示词：整段复制给 AI 助手（装环境 + 下模型 + 跑通 + 验证）
├── WORKFLOW.md              处理阶段流程说明书（AI 助手开始处理前必读）
├── requirements.txt          钉死的依赖版本
├── requirements-torch.txt    torch（cu128 专用 index）
├── THIRD_PARTY_NOTICES.md    依赖与模型许可
├── LICENSE
├── README.md                 中文 README（本文件）
└── README.en.md              英文版 README
```

> 历史上的 `ocr/`（PP-OCR 硬字幕识别）与 `tools/`（硬字幕检测 + Gemini 翻译）都已移除：
> 前者实测效果不佳，后者依赖作者本机的 Chrome 与 Gemini 界面。仓库现在只做语音字幕。
