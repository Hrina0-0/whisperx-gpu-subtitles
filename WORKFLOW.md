# WORKFLOW.md —— 处理阶段流程说明书

这份文件是给 AI 助手看的**硬性规则**，只在「开始处理视频」这个阶段生效。
`PROMPT.md`（一键提示词）负责问路、克隆、装环境；**真正开始处理之前，必须先完整读完这份文件，再动手**。

本文件是 `AGENTS.md` 在处理阶段的执行细则：参数表、报错处理仍然看 `AGENTS.md`；
处理阶段如果两边说法不一致，以本文件为准。

## 0. 一句话

只用仓库自带的入口出字幕：`asr/transcribe.py` 或 `asr/batch_run.py`。
不要自己写识别脚本，不要自己拼 SRT，不要自己算时间码。

## 1. 为什么只能用这两个入口（先看懂，再执行）

- 这套工具的时间轴**不是**识别模型给的时间戳，而是 `asr/timeline.py` 用
  **VAD 语音区间 + 逐字（词）CTC 强制对齐**算出来的：
  - 静音 ≥ 0.8 秒就断开识别块，块的起点锚在 VAD 的发声点上；
  - 对齐窗口两端锚 VAD 语音区间，只留约 0.3 秒余量（窗口最多提前 0.5 秒）；
  - 所以长静音之后的字幕不会越到后面越晚。
- 只要绕开入口（自己调 faster-whisper / whisperx / torch 的模型，或者拿识别模型的段级时间戳拼 SRT），
  上面这些锚定就全没了：字幕会滞后，而且**不会有任何报错提醒你**。
- 所以入口是唯一的。不要「优化」「简化」「自己实现」。

## 2. 处理前自己查这四件事（不要问用户）

1. 虚拟环境：`asr/.venv` 在；用它的 python，不要用系统 python。
2. 模型：`asr/models/large-v3-turbo/model.bin` 在；`asr/models/silero-vad/hubconf.py` 在
   （VAD 随仓库发布，**不用下载**，约 5.6 MB）。
3. 对齐模型：`asr/models/<对齐模型目录>/config.json` 在；目录名用 `scripts\fetch_models.py --list` 查。
4. 输出目录：`<仓库根>\out\`（没有就建）。不要往视频旁边写，不要覆盖用户已有的字幕。

## 3. 唯一推荐的跑法（串行）

把视频路径写进一个清单文件（UTF-8，每行一个完整路径，`#` 开头是注释），然后：

```powershell
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\asr\batch_run.py" "<清单文件>" --lang auto --name-from-source --out "<仓库根>\out" --dump-asr-dir "<仓库根>\out" --skip-existing --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10
```

- `batch_run.py` 本身就是串行的；一次只跑一个任务，不要并行，主任务在跑时不要起别的重活。
- 只有一支视频也可以直接用 `asr/transcribe.py`（参数同上，去掉 `--skip-existing`）。
- 产出：`<仓库根>\out\<视频名>.srt` 和 `<视频名>.asr.json`。
- `--skip-existing` 必须和 `--out` 一起给才生效；它会跳过已经有字幕的视频，
  不要为了「再跑一遍」把它去掉（重跑要重新过一遍显卡，很贵）。
- 语种用 `--lang auto`，不要问用户，也不要按视频标题猜。

## 4. 参数：只允许动这些，其余一律用默认值

允许：`--lang`、`--out`、`--name-from-source`、`--dump-asr-dir`、`--skip-existing`、
`--cpu-threads`、`--priority`、`--gpu-duty`、`--align-batch-seconds`、`--align-model-dir`、`--model`。

下面这些**不许动**（改了会破坏时间轴锚定，或者把已知问题放回来）：

| 参数 | 默认 | 为什么不能动 |
|---|---|---|
| `--clip-gap` | 0.8 | 静音多长就断识别块；调大就不再断块，长静音后必然滞后 |
| `--clip-max` | 30 | 识别块最长多少秒 |
| `--min-region` | 0.8 | 过滤过短的 VAD 碎片；调成 0 会把换气、演示音乐放回来，模型会幻觉出句子 |
| `--min-logprob` | -1.0 | 过滤低置信度片段 |
| `--use-asr` / `--use-asr-dir` | 不填 | 会复用旧的 asr.json，时间轴是上一次的 |
| `--vad-backend` / `--vad-offset` / `--vad-max-speech` | auto / 不填 / 30 | VAD 是整条时间轴的地基，保持默认 |
| `--check` / `--no-check` | 默认 | 保持默认 |

`--no-align` 只有一种情况允许加：这支视频的语种没有内置对齐模型（不在 ja / zh / en / ko）。
加了就没有词级时间戳，必须在汇报里说明。

## 5. 语种与对齐模型

- 某支视频探出的语种和已下的对齐模型不是同一种：静默补下那一份
  （`scripts\fetch_models.py --lang <语种>`），不要问用户，最后在汇报里说明。
- 语种不在 ja / zh / en / ko：这支改用 `--no-align` 出粗略字幕，并在汇报里明确说明。

## 6. 处理中：静默

- 不汇报进度、不提问、不弹窗、不开图形界面。
- 缺什么自己照 `AGENTS.md` 处理；实在处理不了，把报错原文记下来。
- 某支失败：记下报错原文，继续下一支，最后一起汇报。不要悄悄重试很多遍。

## 7. 验收（必做，而且必须自己读数字）

对每支视频跑（第二个、第三个参数是 `out` 里的**文件名**，不要写完整路径）：

```powershell
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\check_output.py" "<仓库根>\out" "<视频名>.asr.json" "<视频名>.srt"
& "<仓库根>\asr\.venv\Scripts\python.exe" "<仓库根>\test\measure_restart_lag.py" "<仓库根>\out" --asr "<视频名>.asr.json" --srt "<视频名>.srt"
```

**这两个脚本永远返回 0，它们只打印数字** —— 所以必须自己读数，并把完整输出原文贴给用户，
不许只说一句「通过」。

出现下面任何一条，就**不许说完成**：

1. `check_output.py` 打印的「整条落在语音区间外的 N 条」里 N 不是 0；
2. `check_output.py` 打印的「重新起句点 N 处没有字幕盖住」里 N 不是 0；
3. `measure_restart_lag.py` 打印的「滞后 > 1s 的起句点：N/M」里 N 不是 0
   （没有重新起句点时这一行不出现，视为通过）；
4. `check_output.py` 打印的字数差超过 ±1%。

再抽查 3–5 条字幕：文本是不是这段视频里说的话、起止时间是否落在有人声的区间；
时间码不能重叠、不能倒序、不能有 0 时长的条目。

踩到红线怎么办：先检查是不是漏了 `--lang auto` 或误加了 `--no-align`；
把完整输出贴给用户并说明你的判断，**不要自己改代码去「修」**。

## 8. 汇报（一次性，必须包含这些）

- 每支视频的 SRT 完整路径、识别出的语种、条数
- `measure_restart_lag.py` 打印的「语音区间 N 段，字幕 M 条」那一行（只有真走了这套流程才会有这行数字）
- `check_output.py` 和 `measure_restart_lag.py` 的**完整输出原文**
- 抽查的 3 条字幕（文本 + 起止时间）
- 实际耗时、显存占用（`nvidia-smi` 里的数字）
- 实际下了 / 补下了哪一份对齐模型
- 哪几支失败、报错原文是什么
- 你没有验证的部分
- 在仓库根目录跑 `git status --short` 的输出：**只允许出现 `?? out/`**
  （`.asr.json` 没被 `.gitignore` 忽略，所以会显示这一行）。
  出现 ` M ` 开头的行 = 你改了仓库里的文件，必须如实报告。

## 9. 不要做这些

- 不要自己写识别脚本；不要直接调 faster-whisper / whisperx / torch 的模型；
  不要自己拼 SRT；不要用识别模型的段级时间戳生成时间码。
- 不要改仓库里的任何文件（代码、requirements、README、AGENTS.md、PROMPT.md 都不许改）。
  缺包就复制一份 requirements 到临时目录放宽那一行。
- 不要把 `asr/.venv/`、`asr/models/`、`out/`、`asr_cache_*/`、`*.asr.json`、日志提交进 git 或上传。
- 不要改 `asr/models/large-v3-turbo/` 的目录名。
- 不要把用户的真实路径、显卡型号、账号信息写进仓库文件或提交信息。
- 目标字幕已经存在且时间轴正常时不要重跑。
- 不要删用户机器上的东西；你自己建的临时文件（如 `out\_probe\`）可以删。
- 不要并行跑多个识别任务。

## 10. 常见问题

- 显存不够：先把 `--align-batch-seconds` 调到 5；还不行用 `--align-device cpu`，并先告诉用户会明显变慢。
- 下载慢：`fetch_models.py` 加 `--endpoint https://hf-mirror.com`。
- VAD 报「本地没有 silero VAD 缓存」：`asr/models/silero-vad/` 被删了或没克隆全。
  它随仓库发布，从仓库重新取回即可，不要去网上另下。
