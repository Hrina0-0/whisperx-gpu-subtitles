# AGENTS.md —— 在这份仓库里干活的 AI 助手看的说明

你是在**改这份仓库 / 给它写代码 / 跑测试**的助手。
如果你只是要**替终端用户装好并用起来**，看 `PROMPT.md` 和 `WORKFLOW.md` 就够了，不用看这份。

## 0. 这是什么

命令行工具：把有人说话的视频识别成带词级时间戳的 SRT 字幕。

时间轴**不是**识别模型给的，是 `asr/timeline.py` 用 VAD 语音区间 + 逐字（词）CTC 强制对齐算出来的：
静音 ≥ 0.8 秒断识别块、块起点锚在 VAD 发声点、对齐窗口两端各留约 0.3 秒余量。
**入口只有 `scripts/run.py`（推荐）和 `asr/transcribe.py`。** 不要自己拼 SRT、自己写识别脚本、
自己算时间码 —— 绕开入口，锚定就没了，而且不会报任何错。

## 1. 跑起来

```powershell
# 装环境（Windows；默认镜像优先、官方源兜底，-Official 可反过来）
powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
# Linux / macOS
bash scripts/setup_env.sh

# 处理一支视频（Windows）
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 "<视频路径>"
# 任何平台
python scripts/run.py "<视频路径>" --out out
```

`setup_env.ps1` 自己找 Python 3.13、预检显卡和磁盘、装依赖、只下识别模型；
`run.py` 自己探语种、只补那一份对齐模型、处理视频、跑自检、打印 `[report]` 段。
`run.py` 默认两趟；`--one-pass` 也能跑通（实测产物逐字节相同），只是对齐失败时得重跑识别。

机器上只有 PowerShell 7 时把 `powershell` 换成 `pwsh`（`-File` 保留）。
`.ps1` 文件是 **UTF-8 with BOM** —— Windows 自带的 PowerShell 5.1 在中文系统上
按 GBK 解码无 BOM 的脚本，会把中文和后面的 ASCII 一起吃掉，直接 ParserError。
**改这些脚本时不要把 BOM 弄掉**（`.gitattributes` 是 `* text=auto`，不会自动补）。

单条命令跑（调试用，参数直通 `asr/transcribe.py`）：

```powershell
asr\.venv\Scripts\python.exe asr\transcribe.py "<视频>" --lang auto --no-align --out out\_asr --dump-asr-dir out
asr\.venv\Scripts\python.exe asr\transcribe.py "<视频>" --lang ja --use-asr-dir out --out out
```

## 2. 常用参数（默认值一般不用动）

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--lang` | `ja` | `auto` = 从音频里探语种，每支视频重新探 |
| `--out` | 无 | 输出目录 |
| `--name-from-source` | 关 | 输出文件名跟随视频名 |
| `--dump-asr-dir` / `--use-asr-dir` | 无 | 识别结果落盘 / 复用它（两趟跑法） |
| `--no-align` | 关 | 只识别不对齐 |
| `--align-device` | 跟 `--device` | `cpu` 很慢（13 分钟没跑完一支 25 分钟视频），只当最后手段 |
| `--align-batch` | 1 | 不要改：批量前向在 cuDNN 上形状病态（一条 0.03 秒，4 条一批 18 秒） |
| `--align-batch-seconds` | 不设（内部按 16） | 默认 `--align-batch 1` 时是空操作；显式给了会打 `[warn]` 提醒 |
| `--format` | `srt` | 还有 vtt / txt / tsv / json / aud |
| `--max-line-width` / `--max-line-count` | 按语种 | 日中 25 字 1 行，其他 42 字 2 行 |
| `--cpu-threads` / `--priority` / `--gpu-duty` | 4 / below / 1.0 | 机器上还有别的活时降优先级 |

**不要动的默认值**：`--clip-gap 0.8`、`--clip-max 30`、`--min-region 0.8`、`--min-logprob -1.0`、
`--check`（漂移自检）、`--vad-*`。这些是实测调出来的，改了长视频的字幕起点会漂。

## 3. 显存（8 GB 卡）

对齐窗口长度各不相同 → PyTorch 的 caching allocator 会为每种尺寸各留一块显存，
而且只涨不跌。旧写法是「每 8 个窗口清一次缓存」，清得太晚：
实测一支 25 分钟视频的对齐阶段整卡峰值冲到 **6,102 MiB**，
8GB 的卡只剩 2GB 余量，再长一点的视频就触发 WDDM 换页 ——
GPU 前向从 0.03 秒变成 200 秒以上，整批卡死（症状：对齐阶段十分钟没有任何 SRT）。

现在代码里有两道防线：

1. `asr/aligner.py` 的 `_release_cache()` 看真实占用：缓存块比「模型上卡时的基线」
   多涨超过 300 MiB 就立刻 `empty_cache()`（阈值可用 `WHISPERX_ALIGN_HEADROOM_MIB` 调）。
   实测整卡峰值 **6,102 → 2,998 MiB**，对齐耗时 23.9 → 21.0 秒，产物逐字节相同。
2. `asr/transcribe.py` 在对齐之前把识别模型从显存放掉（会打印 `[mem] 识别模型已从显存释放…`）。

实测一支 25 分钟视频（整卡口径，含系统桌面和其它程序）：
**两趟 241.5 秒、整卡峰值 3,144 MiB**（改之前是 243.7 秒 / 6,118 MiB）；
一趟也跑得通了 —— **215.9 秒、整卡峰值 3,121 MiB**，产物与两趟**逐字节相同**。
所以「一趟会卡死」这个结论已经过期了；默认仍然走两趟，是因为对齐失败时不用重跑识别。

**显存数字是整卡口径**：`nvidia-smi --query-gpu=memory.used` 报的是整张卡已用显存，
包含系统桌面和其它程序，所以同一台机器上不同时刻能差出好几百 MiB。
`run.py` 的 `[report]` 会同时打出**整卡峰值**和**起点基线**，看差值才准。

第二趟必须显式 `--lang`（`run.py` 已经带上）：漏掉会退回 42 字 / 2 行的默认断行。

## 4. 验收（改完代码一定要跑）

```powershell
asr\.venv\Scripts\python.exe test\check_output.py out <视频名>.asr.json <视频名>.srt
asr\.venv\Scripts\python.exe test\measure_restart_lag.py out --asr <视频名>.asr.json --srt <视频名>.srt
```

两个体检脚本都有退出码（0 通过 / 1 有红线 / 2 读不到文件）：

- **红线 1**：字幕整条落在语音区间外的条数必须为 0。
- **红线 2**：重新起句滞后超过 1 秒的处数必须为 0。
- **红线 3**：ASR 原文与字幕字数差在 ±1% 以内。

另外两个数字不是红线，报给用户即可：`重新起句点 N 处没有字幕盖住`（只给 50 毫秒容差，
真视频几十处正常）、`另有 K 处重新起句识别不出内容`（伴奏被当成语音，不是时间轴的问题）。

改 `test/` 里的阈值（`CHAR_DIFF_LIMIT`、`LAG_LIMIT`）之前先想清楚：这两个数字是用户验收的依据。

## 5. 仓库结构

```
asr/transcribe.py       主入口：VAD → 识别 → 对齐 → 断句 → 写 SRT
asr/timeline.py         VAD 区间 + 对齐窗口 + 词级时间戳
asr/aligner.py          CTC 强制对齐（wav2vec2）
asr/vad.py              silero VAD
asr/subtitle_writer.py  断句与 SRT / VTT / TSV 写出
asr/batch_run.py        按清单批量跑
scripts/setup_env.ps1   装环境（Windows）
scripts/setup_env.sh    装环境（Linux / macOS）
scripts/run.py          处理 + 自检 + 汇报（只用标准库）
scripts/run.ps1         run.py 的 Windows 包装
scripts/fetch_models.py 下模型
test/check_output.py    字数 / 区间 / 起句点体检
test/measure_restart_lag.py  重新起句滞后体检
```

`asr/models/` 下的模型不入库（`.gitignore`），只有 `asr/models/silero-vad` 随仓库带。

## 6. 改这份仓库时

- 不动时间轴语义：VAD 锚点、对齐窗口、断句规则是产物质量的根。
- 不把 `test/` 的阈值改成「好看」的数字。
- 不在文档里写显卡型号、真实路径、机器名。
- 文档里出现的命令行参数必须真实存在（改参数就同步改文档）。
- 文档里写的空间数字要跟实测一致（虚拟环境约 8.0 GB，不是 5.4 GB）。
- `.ps1` 保持 UTF-8 with BOM（见第 1 节）；改完用 Windows 自带的 `powershell`（5.1）
  跑一次 `Parser::ParseFile` 复核，别只在本机的 PowerShell 7 上验。
- 改完跑一遍 `test/` 下那两个体检脚本。
