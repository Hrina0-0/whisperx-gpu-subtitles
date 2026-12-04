# PROMPT.md —— 一键提示词

**怎么用**：把下面代码块里的内容**整段复制**，粘贴给能跑终端的 AI 助手
（MiniMax Code、Claude Code、Cursor、Codex 等）。

它只会问你两件事：**装在哪个目录**、**要处理哪个视频**。
环境和识别模型它会先问你要不要装，你同意之后才动手；语种它会自己从你的视频里探出来，
然后只补下对应的那一份逐字（词）对齐模型；接着它会先读仓库里的《流程使用说明书》
（`WORKFLOW.md`）再开始处理，全程静默，跑完验收过才一次性把结果告诉你。
中间不会弹任何窗口，也不会问你别的。

这份内容和 `README.md`「让 AI 助手替你装（推荐）」里的提示词块是同一份，
区别只是这里方便你直接把文件丢给 AI 助手。

---

## 提示词正文（从这里开始复制）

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
