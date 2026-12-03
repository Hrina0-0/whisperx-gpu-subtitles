# PROMPT.md —— 一键提示词

**怎么用**：把下面代码块里的内容**整段复制**，粘贴给能跑终端的 AI 助手
（MiniMax Code、Claude Code、Cursor、Codex 等），再补一句你的视频路径就行；不补也可以，它会自己问你。

这份内容和 `README.md`「让 AI 助手替你装（推荐）」里的提示词块是同一份，
区别只是这里方便你直接把文件丢给 AI 助手。

---

## 提示词正文（从这里开始复制）

```text
请你帮我在这台电脑上装好并跑通这个字幕工具：https://github.com/Hrina0-0/whisperx-gpu-subtitles
它是一个命令行工具：把有人说话的视频识别成带词级时间戳的 SRT 字幕。

我不懂命令行，所以请你全程自己动手，不要把一长串命令甩给我；
实在跑不了，就把卡在哪一步、缺什么、报错的原文告诉我。

### 你要做的事（按顺序）

1. 下载：先问我希望放在哪个目录，不要放进系统临时目录。
   用 Release 页面的 Source code (zip)（https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest）或者 git clone。
2. 装环境：先探测我的系统、Python、有没有 NVIDIA 显卡、空闲磁盘，再决定怎么装。
   虚拟环境建在 <仓库根>/asr/.venv。
3. 下模型：先问我要处理什么语种的视频、要不要词级时间戳、磁盘愿意给多少，再只下用得到的。
4. 跑通第一支视频：一次只跑一个任务，不要并行。
5. 验证并汇报：按下面「跑完这样告诉我」的格式把结果给我。

### 先问我这三件事（缺了就问，不要猜）

- 视频的完整路径。路径不存在就问我，不要自己挑一个别的视频。
- 语种。已知就写 --lang ja|ko|zh|en；不确定用 --lang auto。
  不要按视频标题判语种，标题和音轨经常不一致。
- 目标字幕文件。如果同目录已经有一个不是我用这个工具做出来的字幕
  （尤其文件名带「中文字幕」「翻译」「字幕」之类），停下来问我，或者用 --out 放到别的目录。
  绝不能覆盖我自己做的字幕。

### 我这台机器可能不满足（先告诉我，再动手）

- 没有 NVIDIA 显卡或驱动不正常：这个工具是为 CUDA 显卡写的。
  可以装 CPU 版试，但会慢到不实用，要我明确同意才装。
- 磁盘空闲不够 20GB：把缺多少告诉我，让我决定清盘还是换目录。
- Python 不是 3.13：先按 3.13 试；某个包版本装不上，就复制一份 requirements.txt 到临时目录放宽那一行，
  不要改仓库里的文件。
- Linux / macOS：完全可以装，只是仓库里的 .ps1 脚本不能用，改成直接调 <venv>/bin/python asr/transcribe.py。
- 显存不够：先把 --align-batch-seconds 调到 5，还不行用 --align-device cpu，并先告诉我会明显变慢。

### 空间：先报给我，我同意再下

| 项目 | 体积 |
|---|---|
| 仓库本体（解压后） | 约 6 MB |
| 虚拟环境 asr/.venv/ | 约 5.4 GB |
| 识别模型 large-v3-turbo（必下） | 约 1.5 GB |
| 对齐模型 · 英语 | 约 0.35 GB |
| 对齐模型 · 日语 / 中文 / 韩语 | 各约 1.2 GB |

合计：只装环境约 5.4 GB；只要粗略文本（跑的时候加 --no-align）约 6.9 GB；
一种语言约 7.3–8.1 GB；两种语言约 8.5 GB；四种语言全下约 10.8 GB。
开始下之前，把「总共要下多少、磁盘还剩多少」告诉我。

### 详细步骤以仓库里的文档为准

下载完先读 <仓库根>/AGENTS.md —— 那是给你看的完整操作手册
（环境检查、安装、真实参数表、验证、常见报错、不要做什么）。
这份提示词和它不一致时，以 AGENTS.md 为准。

### 跑第一支视频（参数以 asr/transcribe.py --help 为准）

Windows：

cd <仓库根>\asr
.\sub.ps1 "<我的视频路径>" --lang <语种> --out "<输出目录>" --dump-asr "<输出目录>\asr.json" --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10

Linux / macOS（没有 sub.ps1，参数一样）：

<仓库根>/asr/.venv/bin/python <仓库根>/asr/transcribe.py "<我的视频路径>" --lang <语种> --out "<输出目录>" --dump-asr "<输出目录>/asr.json" --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10

顺手把 ASR 原文导出成 asr.json，下一步验证要用。

### 验证（跑完必做，不要只报「完成了」）

Windows：

& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\check_output.py" "<输出目录>"
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\measure_restart_lag.py" "<输出目录>"

Linux / macOS：

<仓库根>/asr/.venv/bin/python <仓库根>/test/check_output.py "<输出目录>"
<仓库根>/asr/.venv/bin/python <仓库根>/test/measure_restart_lag.py "<输出目录>"

两个脚本都读同一个目录里的 asr.json 和 subtitle.srt。
再人工抽查 3–5 条字幕：文本是不是这段视频里说的话、起止时间是否落在有人声的区间；
时间码不能重叠、不能倒序、不能有 0 时长的条目。

### 跑完这样告诉我

- SRT 的完整路径、识别出的语种、条数
- 抽查的 3 条字幕（文本 + 起止时间）
- check_output.py 和 measure_restart_lag.py 的输出
- 实际耗时、显存占用（nvidia-smi 里的数字）
- 你没有验证的部分

### 不要做这些

- 不要并行跑多个识别任务；主任务在跑的时候不要起别的重活。
- 不要把 asr/.venv/、asr/models/、asr_cache_*/、*.asr.json、日志提交进 git 或上传。
- 不要改 asr/models/large-v3-turbo/ 的目录名。
- 不要把我的真实路径、显卡型号、账号信息写进仓库文件或提交信息。
- 目标字幕已经存在且时间轴正常时不要重跑——重跑要重新过一遍显卡，很贵。
- 不要为了「顺手清理」删我机器上的东西；要删先问。
- 失败就把报错原文贴给我，不要悄悄重试很多遍。
```
