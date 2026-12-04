# AGENTS.md —— 给 AI 助手的操作手册

你（AI 助手）正在替用户安装并使用这个仓库。它是一个**命令行**字幕工具：
把有人说话的视频识别成带词级时间戳的 SRT 字幕。

**你的任务**：下载 → 装环境 → 下模型 → 跑通第一支视频 → 验证 → 把结果报给用户。
本文件是流程的唯一权威。仓库根目录 `README.md` 讲定位和原理，`asr/README.md` 讲细节，需要时再查。
仓库根目录的 `PROMPT.md` 是给用户的一键提示词：用户把那一整段复制给你，你照着做就行。
本文件是完整操作手册，细节（参数表、报错处理、验证脚本）以本文件为准。
仓库根目录的 `WORKFLOW.md` 是处理阶段的流程说明书：**开始处理视频之前必须先完整读它**；
处理阶段的硬性规则（唯一入口、参数白名单、验收判据、汇报必含项）以它为准。
用户如果是用 `PROMPT.md` 的一键提示词找你：第 0 节的**语种**和**目标文件**不用问
（语种自动识别 `--lang auto`，输出固定 `<仓库根>/out`），其余仍照本文件做。

用户多半不懂命令行。**你能自己跑的就自己跑**，不要把一长串命令甩给用户；
跑不了就把卡在哪一步、缺什么、报错的原文说清楚。

---

## 0. 开工前先确认三件事（缺了就问，不要猜）

1. **视频路径**：用户要处理的视频文件完整路径。路径不存在就问，**不要自己挑一个别的视频**。
2. **语种**：已知就写 `--lang ja|ko|zh|en|…`；不确定用 `--lang auto`。
   **不要按视频标题判语种**，标题和音轨经常不一致（实测过日文标题 + 英语旁白）。
   容器里的 `lang` tag 也不可信。
3. **目标文件**：默认输出到视频同目录的 `subtitle.srt`（加 `--name-from-source` 就是 `<视频名>.srt`）。
   **写之前先看目标路径是否已存在**——如果已存在且不是本工具产出的（尤其文件名带「中文字幕」「翻译」「字幕」之类），
   **停下来问用户**，或改用 `--out <别的目录>`。绝不能覆盖用户自己做的字幕文件。

环境不满足（见第 1 节）就把原因告诉用户并停下，不要硬装。

---

## 1. 环境检查

Windows（PowerShell）：

```powershell
python --version                       # 需要 3.13（实测）；3.11 / 3.12 未测
nvidia-smi                             # 需要 NVIDIA 显卡、显存 ≥ 8GB、驱动正常
Get-PSDrive C | Select-Object Used,Free  # 空闲磁盘 ≥ 20GB
```

| 情况 | 怎么办 |
|---|---|
| NVIDIA 显卡 + 显存 ≥ 8GB | 正常装 |
| NVIDIA 但显存 < 8GB | 能装，但要把 `--align-batch-seconds` 调到 5 以下，显存仍不够就用 `--align-device cpu`。**先告诉用户会明显变慢**，让用户决定 |
| 没有 GPU / 非 NVIDIA | 不要装。告诉用户这个项目需要 CUDA 显卡 |
| 磁盘空闲 < 20GB | 告诉用户缺多少，让用户决定清盘还是换目录 |
| Linux / macOS | `asr/` 核心能跑，但 `scripts/setup_env.ps1`、`asr/sub.ps1`、`cleanup.ps1` 不能用 → 走第 2 节「手动」 |

---

## 2. 下载与安装

仓库：<https://github.com/Hrina0-0/whisperx-gpu-subtitles>

**下载**（二选一，问用户想放哪个目录；不要放进系统临时目录）：

- 一键下载：<https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest> → 页面下方 `Source code (zip)`，解压
- 或者 `git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git`

仓库里**没有虚拟环境、没有模型**，必须自己装。**先告诉用户总下载量**（venv 约 5.4GB、识别模型约 1.5GB、
每种语言的对齐模型 0.35–1.2GB；ja / zh / en / ko 四种对齐合计约 3.9GB，连识别模型约 5.4GB），
不要闷头下完。按需求算好的合计表在 `README.md` 的「空间占用」一节，用户问「要占多少空间」就照那张表答。

```powershell
# 在仓库根目录
.\scripts\setup_env.ps1                 # 建 asr\.venv + 装依赖 + 下模型（默认 ja,zh,en,ko）
.\scripts\setup_env.ps1 -Lang ja,ko     # 只下用得到的语言的对齐模型
.\scripts\setup_env.ps1 -SkipModels     # 先只装环境，模型之后再说
```

手动（Linux / macOS，或脚本跑不通时）：

```bash
python -m venv asr/.venv
asr/.venv/bin/python -m pip install -r requirements-torch.txt   # torch cu128
asr/.venv/bin/python -m pip install -r requirements.txt
asr/.venv/bin/python scripts/fetch_models.py --lang ja,zh,en,ko
```

- 网络慢：`python scripts/fetch_models.py --endpoint https://hf-mirror.com --lang <语种>`
- 先看要下什么：`python scripts/fetch_models.py --list`；重下加 `--force`；只下识别模型加 `--asr-only`
- `fetch_models.py` 只下真正会被加载的文件（跳过 `optimizer.pt`、`*.msgpack`、`*.h5`、训练状态文件；
  仓库里有 `model.safetensors` 时不再下重复的 `pytorch_model.bin`），四种语言合计约 5.4 GB。
  手动用 `huggingface-cli download` 时自己加同样的排除：
  `--exclude "*.msgpack" "*.h5" "optimizer.pt" "rng_state.pth" "scaler.pt" "scheduler.pt" "training_args.bin" "trainer_state.json"`，
  有 safetensors 再加 `--exclude "pytorch_model.bin"`
- 识别模型目录名**必须**是 `asr/models/large-v3-turbo`，`asr/transcribe.py` 找不到就直接报错退出，不会自动下载
- 依赖装不上（常见于 Python 小版本不同）：放宽 `requirements.txt` 里对应那一行的版本

---

## 3. 跑第一支视频

```powershell
cd <仓库根>\asr
.\sub.ps1 "D:\用户给的视频.mp4" --lang ja --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10
```

顺手把 ASR 原文导出来，第 4 节的验证要用：

```powershell
.\sub.ps1 "D:\用户给的视频.mp4" --lang ja --out "D:\out" --dump-asr "D:\out\asr.json" `
  --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10
```

常用参数（都真实存在，含义以 `asr/transcribe.py --help` 为准）：

| 参数 | 默认 | 什么时候用 |
|---|---|---|
| `--lang` | `ja` | 语种；不确定用 `auto` |
| `--out` | 源文件同目录 | 指定输出目录 |
| `--output-name` | `subtitle` | 输出文件名（不含扩展名） |
| `--name-from-source` | 关 | 用视频名当输出名，批量时用 |
| `--format` | `srt` | 其它：`vtt / txt / tsv / json / aud / all` |
| `--cpu-threads` | 4 | CPU 线程上限，别调高 |
| `--priority` | `below` | 进程优先级 `normal / below / idle` |
| `--gpu-duty` | 1.0 | 设 0.7 给用户其它程序留显卡余量 |
| `--align-batch-seconds` | 16 | 建议 10；显存不够就 5 |
| `--align-device` | 跟 `--device` | 显存不够时用 `cpu` |
| `--no-align` | 关 | 只看识别文本时用（时间轴变粗） |
| `--min-logprob` | -1.0 | 幻觉太多时调到 `-0.5`（更狠，但背景音乐压人声时可能连真人说话一起丢） |
| `--hotwords` | 无 | 专有名词老错：`--hotwords "初音ミク MIDI"` |
| `--max-line-width` / `--max-line-count` | 按语种 | 排版；改了不必重跑 GPU，见第 6 节 |
| `--no-check` | 关 | **不要关**，漂移自检默认就开，它的输出要报给用户 |

**一次只跑一个任务。** 不要并行、不要在主任务跑的时候起对照实验，会把用户机器的 CPU / 显存 / 磁盘 IO 占满。

批量（串行）：

```powershell
# 清单：每行一个视频路径，UTF-8，# 开头是注释
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\asr\batch_run.py" "D:\list.txt" --lang ja --name-from-source --out "D:\out"
```

`batch_run.py` 把清单和其余参数原样转给 `transcribe.py`。
`--skip-existing` 可以断点续跑，但**它只在同时给了 `--out` 时才生效**（不给 `--out` 不会跳过任何视频）。

---

## 4. 验证（跑完必做，不要只报「完成了」）

```powershell
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\check_output.py" "D:\out"
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\measure_restart_lag.py" "D:\out"
```

两个脚本都读同一个目录里的 `asr.json`（`--dump-asr` 产出）和 `subtitle.srt`。
（文件名不同时：`check_output.py <目录> [asr.json] [subtitle.srt]`、`measure_restart_lag.py <目录> --asr x.json --srt y.srt`）

然后人工抽查：

1. SRT 存在且非空；数条数（`Select-String -Pattern '-->'`）。
2. 抽 3–5 条 cue 念出来：文本是不是这段视频里说的话、起止时间是否落在有人声的区间。
   视频自带硬字幕或官方字幕时，直接拿它对照专有名词。
3. 时间码不能重叠、不能倒序、不能有 0 时长的 cue。
4. 报给用户：**SRT 完整路径、语种、条数、抽查的 3 条、`check_output.py` / `measure_restart_lag.py` 的输出、
   实际耗时、显存占用（`nvidia-smi`）**，以及你**没有验证**的部分。

---

## 5. 不要做这些

- 不要并行跑多个识别进程；主任务跑的时候不要起别的重活。
- 不要把 `asr/.venv/`、`asr/models/`（随仓库发布的 `silero-vad` 除外）、`asr_cache_*/`、`*.asr.json`、日志提交进 git 或上传。
- 不要改 `asr/models/large-v3-turbo/` 的目录名。
- 不要把用户的真实路径、显卡型号、账号信息写进仓库文件或提交信息。
- 不要覆盖用户自己做的字幕文件（见第 0 节第 3 条）。
- 目标 SRT 已存在且时间轴正常时不要重跑——重跑要重新过一遍 GPU，很贵。
- 不要为了「顺手清理」删用户项目里的东西；要删先问。
- 失败时把报错原文贴给用户，不要悄悄重试很多遍。

---

## 6. 改字 / 改排版不必重跑 GPU

识别结果可以缓存成 `*.asr.json`，之后只改排版：

```powershell
# 首次：导出缓存
.\sub.ps1 "D:\视频.mp4" --lang ja --dump-asr-dir "<仓库根>\asr_cache_x"
# 之后：只重排（跳过识别，不加载 ASR 模型）
.\sub.ps1 "D:\视频.mp4" --lang ja --use-asr-dir "<仓库根>\asr_cache_x" --max-line-width 16 --max-line-count 2
```

**重排时只给 `--use-asr-dir`，不要同时给 `--dump-asr-dir`**（会覆盖缓存）。

改错字要改缓存里的词文本，**时间戳一个都不许动**。仓库不自带修正脚本；
你自己写的话必须满足：1:1 替换保持每个词的 `start` / `end` 不变，词数变化时在原时间跨度内按字符插值，
改完做一次「文字与时间戳」双回归（文字一字未变、起点不变）。

---

## 7. 常见报错

| 现象 | 原因 | 处理 |
|---|---|---|
| `[error] 模型目录不存在` | 没下识别模型 | `python scripts/fetch_models.py --asr-only` |
| `Torch not compiled with CUDA enabled` | 装成了 CPU 版 torch | 重装 `requirements-torch.txt`（cu128 专用 index） |
| CUDA out of memory / 对齐每批都重试 | 批太大，或显存被别的程序占着 | `--align-batch-seconds 5`，关掉吃显存的程序；仍不行 `--align-device cpu` |
| 字幕比人声晚好几秒 | 时间轴策略被换掉了 | 确认用的是仓库里的 `asr/timeline.py`（锚 VAD 发声点），别换成 whisperx 自带对齐 |
| 伴奏 / 静音段冒出一堆重复句子 | 幻觉 | `--min-logprob -0.5`；先 `--no-align` 看识别文本定位问题段 |
| 语种判错 | 按标题或容器 tag 判了 | 显式给 `--lang` |
| 装依赖报 numpy / pandas / opencv 版本不存在 | Python 小版本不同 | 放宽 `requirements.txt` 里对应那行 |
| 路径里的中文 / 日文 / 韩文文件名报错 | 命令行编码问题 | 把路径写进清单文件用 `batch_run.py` 跑，或用 Python 遍历目录定位文件，别手打非 ASCII 参数 |

---

## 8. 仓库结构速查

```
asr/transcribe.py        主程序（识别 + 对齐 + 排版 + 输出）
asr/timeline.py          时间轴（锚 VAD 发声点）
asr/aligner.py           批量 CTC 对齐（自研，替代 whisperx.align）
asr/vad.py               VAD 后端
asr/subtitle_writer.py   断句与输出
asr/batch_run.py         批量串行入口
asr/sub.ps1              一键调用（Windows）
scripts/setup_env.ps1    建 venv + 装依赖 + 下模型（Windows）
scripts/fetch_models.py  按需下载模型（只下必要文件）
PROMPT.md               用户发给你的一键提示词（装环境 + 下模型 + 跑通 + 验证）
WORKFLOW.md             处理阶段的流程说明书（开始处理前必读：唯一入口、参数白名单、验收红线、汇报必含项）
test/*.py                验证与探针脚本（check_output / measure_restart_lag 等）
cleanup.ps1              缓存清理（Windows）
```
