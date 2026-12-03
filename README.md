# 字幕工具箱

两个互相独立的目录，处理两类完全不同的字幕来源：

| | [`asr/`](asr/README.md) | [`tools/`](tools/README.md) |
|---|---|---|
| 干什么 | 从**音频**里识别说话内容 | 从**画面**里抠出烧录字幕并翻成中文 |
| 适用 | 有人说话的视频 | 没声音、只有硬字幕的视频 |
| 引擎 | ctranslate2 + wav2vec2 | 自写检测器 + Gemini 翻译 |
| 环境 | `asr/.venv`（torch 2.8 + cu128） | 复用 `asr/.venv` 的 Python 与 ffmpeg |
| 模型 | `asr/models/`（不在仓库里，按需下载，见下文） | 无（翻译走浏览器里的 Gemini） |

两者**物理隔离**：模型和环境只在 `asr/` 里，`tools/` 只借用它的解释器和 ffmpeg。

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

实测环境：Windows 11、Python 3.13.16、RTX 4070 Laptop 8GB、CUDA 12.8。
依赖版本按这个环境钉死，其中 `numpy 2.5.2` / `pandas 3.1.0` / `opencv-python 5.0.0.93`
都比较新；换 Python 小版本装不上时，先放宽 `requirements.txt` 里对应的那一行。

## 模型按需下载

| 目录 | 内容 | 体积 |
|---|---|---|
| `asr/models/large-v3-turbo/` | Whisper large-v3-turbo（CT2 格式），识别用 | 约 1.5 GB |
| `asr/models/<模型名>/` | 该语言的 wav2vec2 CTC 对齐模型，一张 0.4–2.8 GB | 按 `--lang` |
| `asr/models/silero-vad/` | VAD 快路径，**随仓库发布**（vendored） | 5.7 MB |

- 识别模型目录名**固定**为 `large-v3-turbo`：`asr/transcribe.py` 找不到就直接报错退出，不会自动下载。
- 对齐模型相反：本地缺了会走 HuggingFace 自动下载（落在 `asr/models/hf_cache/`），慢且不可控，所以建议先用 `fetch_models.py` 落盘。
- `python scripts/fetch_models.py --list` 先看要下什么；`--endpoint https://hf-mirror.com` 换镜像；`--force` 重下。
- 对齐模型的目录名取自 `asr/aligner.py` 里 `DEFAULT_ALIGN_MODEL_NAMES` 的仓库名；`en` 是 torchaudio 的 `WAV2VEC2_ASR_BASE_960H`，脚本会自动换成 `facebook/wav2vec2-base-960h` 去下载。

## 平台限制

- `asr/` 核心跨平台：进程优先级在 Windows 走 `SetPriorityClass`、其它系统走 `os.nice`；ffmpeg 由 `imageio_ffmpeg` 注入 PATH。
- `asr/sub.ps1`、`cleanup.ps1`、`tools/*.ps1`、`scripts/setup_env.ps1` 只在 Windows 能跑（`tools/ui.ps1` 用 Win32 驱动 Chrome）。
- `tools/` 整套是**作者本机专用**：它把截图贴进本机 Chrome 里的 Gemini 界面（`copybtn_tpl.png` / `xbtn_tpl.png` 是从这台机器屏幕上截下来的按钮模板），换机器大概率跑不通，这里只作为参考发布。

## 仓库里没有什么

- 虚拟环境 `asr/.venv/`、模型 `asr/models/`（vendored silero-vad 除外）、HF 缓存 `asr/models/hf_cache/`
- ASR 缓存 `asr_cache_*/`、调试与取证产物 `debug/`、临时音频 `tmp_audio/`
- `test/` 只发布 `*.py` 探针脚本，不含基线数据（mp4 / png / srt / json）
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
| 对齐分批调小 | `--align-batch-seconds 10`（默认 16）。wav2vec2-large 的注意力是 O(T²)，一批塞 40 秒音频会把 8GB 显存撑爆；用户开着 Ableton 时显存本来就被占着，每批都 OOM 再拆两半重试，对齐能从 48 秒拖成 10 分钟 |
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

实测（11 分 11 秒日语视频，17 处长静音）：

| | 旧流程 | 新流程 |
|---|---|---|
| 重新起句最大滞后 | +4.61s | **+0.24s** |
| 滞后 > 1s 的点 | 多个 | **0 / 17** |

顺带也比原来的流程快 1.4~1.6 倍。详细说明见 [`asr/README.md`](asr/README.md)。

---

## tools/ —— 硬字幕检测与中文化

四步流水线，每步都能单独跑（**仅限作者本机**，见上文「平台限制」）：

```powershell
cd <仓库根>

# 1) 检测烧录字幕的时间段，切图
.\asr\.venv\Scripts\python.exe .\tools\detect_subtitle.py `
    --video "D:\视频.mp4" --band 486,541 --prefix w3

# 2) 把切好的图发给你自己的 Chrome 里的 Gemini（一次最多 10 张）
.\tools\gemini_batch.ps1 -InDir ".\work\crops" -Prefix w3

# 3) 解析 Gemini 的回复
.\asr\.venv\Scripts\python.exe .\tools\parse_gemini.py `
    --input ".\work\gemini_raw.txt" -o ".\work\translations.json"

# 4) 拼成 SRT 并自检
.\asr\.venv\Scripts\python.exe .\tools\build_srt.py `
    --segments ".\work\segments.json" --translations ".\work\translations.json" `
    -o ".\视频_识别字幕.srt"
.\asr\.venv\Scripts\python.exe .\tools\validate_srt.py ".\视频_识别字幕.srt"
```

翻译走**你本机 Chrome 里的 Gemini**（模型「Flash 高」），不调任何 API，
不写提示词，图直接发。详细说明见 [`tools/README.md`](tools/README.md)。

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
├── tools/                    硬字幕检测 / 翻译 / 拼装工具链
│   ├── detect_subtitle.py    烧录字幕时间段检测 + 切图
│   ├── ui.ps1                Win32 界面自动化（驱动 Chrome、点复制按钮）
│   ├── findcopy.py           在截图里定位 Gemini 回复的「复制」按钮
│   ├── make_template.py      复制按钮模板的生成/校验
│   ├── copybtn_tpl.png       复制按钮模板
│   ├── gemini_batch.ps1      分批把图贴给 Gemini
│   ├── gemini_runall.ps1     整条流水线串起来
│   ├── parse_gemini.py       解析 Gemini 回复 → JSON
│   ├── build_srt.py          JSON → SRT
│   ├── validate_srt.py       SRT 自检
│   └── README.md             详细文档
├── scripts/
│   ├── setup_env.ps1         建 venv + 装依赖 + 下模型
│   ├── fetch_models.py       按需下载模型
│   └── sync_from_work.py     从工作目录同步白名单文件到本仓库
├── test/                     开发期用的探针与对比脚本（只有 *.py）
├── cleanup.ps1               缓存清理
├── requirements.txt          钉死的依赖版本
├── requirements-torch.txt    torch（cu128 专用 index）
├── THIRD_PARTY_NOTICES.md    依赖与模型许可
├── LICENSE
└── README.md
```

> 历史上的 `ocr/`（PP-OCR 硬字幕识别）已经移除：实测效果不佳且已不再使用，
> 现在的硬字幕方案是「自写检测器切图 + Gemini 翻译」，不再做本地 OCR。
