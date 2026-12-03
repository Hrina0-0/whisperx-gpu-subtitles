# PROMPT_MODELS.md —— 提示词：让 AI 助手按需下载模型

**怎么用**：把下面「提示词正文」整段复制，发给能跑终端的 AI 助手；或者直接说
「按仓库根目录的 `PROMPT_MODELS.md` 帮我下模型」。

为什么用提示词而不是只给脚本：`scripts/fetch_models.py` 只会照参数下——不给 `--lang` 它就默认把
日 / 中 / 英 / 韩四种语言全下。提示词让 AI 先问清楚你到底要处理什么语种、要不要词级时间戳、
磁盘还剩多少，再只下用得到的那一份。脚本本身已经会跳过训练残留和重复权重，
四种语言全下也只要约 5.4 GB（整仓库硬拉是 12.0 GB）。

环境还没装好先用 [`PROMPT_INSTALL.md`](PROMPT_INSTALL.md)；要跑完整流程用 [`AGENTS.md`](AGENTS.md)。

---

## 提示词正文（从这里开始复制）

你要替用户给 <https://github.com/Hrina0-0/whisperx-gpu-subtitles> 下载模型。
仓库里**没有模型**，模型按需下载；仓库自带的 `asr/models/silero-vad/`（VAD）已经在了，**不用下**。

**先问清楚用户要做什么，再决定下什么**——不要默认把四种语言全下，也不要下完才报体积。

### 0. 先问用户（缺了就问，不要猜）

1. 要处理的视频是**什么语种**？（不要按视频标题猜，标题和音轨经常不一致；实在不确定就跑 `--lang auto`）
2. 要**词级时间戳**（默认，字幕卡得准）还是只要粗略文本（时间轴会变粗）？
3. 磁盘空闲多少？愿意给模型花多少空间？

问完先报「总共要下多少、磁盘还剩多少」，用户同意再开始下。

### 1. 下什么（用什么下什么）

| 用户要什么 | 下什么 | 体积 |
|---|---|---|
| 任何识别 | 识别模型 `large-v3-turbo`（**必下**） | 约 1547 MB |
| 词级时间戳（默认） | 再加**该语种**的对齐模型 | 每种 360–1217 MB |
| 只要粗略文本 | 只下识别模型，跑的时候加 `--no-align` | 约 1547 MB |
| 要做多种语言 | 每加一种语言就多一份对齐模型 | 按需累加 |

识别模型（目录名**必须**是 `large-v3-turbo`，`asr/transcribe.py` 找不到会直接报错退出，不会自动下载）：

| HuggingFace 仓库 | 落盘目录 | 必要文件 | 体积 |
|---|---|---|---|
| `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | `asr/models/large-v3-turbo/` | `model.bin` + `config.json` + `tokenizer.json` + `vocabulary.json` + `preprocessor_config.json` | 约 1547 MB |

对齐模型（目录名必须和下表一致，`asr/aligner.py` 按名字找；找不到会偷偷走 HuggingFace 自动下载，慢且落到 `asr/models/hf_cache`）：

| 语种 | HuggingFace 仓库 | 落盘目录 | 必要体积 |
|---|---|---|---|
| `ja` | `jonatasgrosman/wav2vec2-large-xlsr-53-japanese` | `asr/models/wav2vec2-large-xlsr-53-japanese/` | 约 1213 MB |
| `zh` | `jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn` | `asr/models/wav2vec2-large-xlsr-53-chinese-zh-cn/` | 约 1217 MB |
| `ko` | `kresnik/wav2vec2-large-xlsr-korean` | `asr/models/wav2vec2-large-xlsr-korean/` | 约 1208 MB |
| `en` | `facebook/wav2vec2-base-960h` | `asr/models/WAV2VEC2_ASR_BASE_960H/`（注意是这个名字，不是仓库名） | 约 360 MB |

其它语言：`asr/aligner.py` 里的 `DEFAULT_ALIGN_MODEL_NAMES` 一共 24 种，目录名取仓库名最后一段；
表里是 torchaudio bundle 名的（`en` 之外的 `VOXPOPULI_ASR_BASE_10K_*` 等）需要自己找对应 HuggingFace 仓库，
或者直接下到任意目录再用 `--align-model-dir <目录>` 指定。

**不要下的**：`large-v3`（5.5 GB，这个项目默认不用）；用不到的语言的对齐模型；`asr/models/silero-vad/`（已随仓库发布）。

### 2. 怎么下（只下必要文件，别整仓库拉）

优先用仓库自带脚本（它已经会跳过无用权重）：

```bash
<py> scripts/fetch_models.py --list          # 先看要下什么，不下载
<py> scripts/fetch_models.py --lang ko       # 识别模型 + 韩语对齐模型
<py> scripts/fetch_models.py --asr-only      # 只要识别模型
<py> scripts/fetch_models.py --lang ko --endpoint https://hf-mirror.com   # 慢就换镜像
<py> scripts/fetch_models.py --lang ko --force                            # 重下
```

脚本跑不通就手动（`huggingface_hub` 已经在 `requirements.txt` 里）：

```bash
# 先看仓库里有哪些文件
<py> -c "from huggingface_hub import HfApi; print('\n'.join(HfApi().list_repo_files('<仓库>')))"
# 只下必要文件（--exclude 可以给多个）
<py> -m huggingface_hub.commands.huggingface_cli download <仓库> --local-dir asr/models/<目录> \
  --exclude "*.msgpack" "*.h5" "optimizer.pt" "rng_state.pth" "scaler.pt" \
            "scheduler.pt" "training_args.bin" "trainer_state.json"
# 仓库里同时有 model.safetensors 和 pytorch_model.bin 时，再加一个 --exclude "pytorch_model.bin"
```

镜像：脚本用 `--endpoint https://hf-mirror.com`；手动下载时设环境变量
（PowerShell `$env:HF_ENDPOINT='https://hf-mirror.com'`；Linux / macOS `export HF_ENDPOINT=https://hf-mirror.com`）。

**为什么一定要排除**：这些仓库里塞了一堆永远用不到的大文件，整仓库拉会白下约 6.6 GB——

| 文件 | 出现在 | 白下多少 | 是什么 |
|---|---|---|---|
| `optimizer.pt` | 韩语 | 2384 MB | 训练用的优化器状态 |
| `pytorch_model.bin`（与 safetensors 重复） | 韩语、英语 | 1208 + 360 MB | 同一份权重的另一种格式 |
| `flax_model.msgpack` | 日语、中文 | 1212 + 1217 MB | Flax 权重 |
| `tf_model.h5` | 英语 | 360 MB | TensorFlow 权重 |
| `rng_state.pth` / `scaler.pt` / `scheduler.pt` / `training_args.bin` / `trainer_state.json` | 韩语等 | 几 MB | 训练残留 |

四种语言全下（**只是模型部分**）：整仓库拉约 **12.0 GB**，按上面排除后约 **5.4 GB**。
再加上虚拟环境约 5.4 GB，合计约 **10.8 GB**；按需求算好的合计表在 `README.md` 的「空间占用」一节。

### 3. 验收（必须做，把结果报给用户）

- 识别模型目录里有 `model.bin`、`config.json`、`tokenizer.json`、`vocabulary.json`、`preprocessor_config.json`
- 对齐模型目录里有 `config.json`、`vocab.json` 和权重（`model.safetensors` 或 `pytorch_model.bin`）
- 报给用户：下了哪些目录、各占多少、磁盘还剩多少
- 有条件就拿一段 30 秒左右的样本真跑一次（命令见 `AGENTS.md` 第 3 节），
  再跑 `test/check_output.py` 确认「识别原文 → 字幕」没有丢字

### 4. 不要做这些

- 不要把模型提交进 git 或上传（`asr/models/` 只有随仓库发布的 `silero-vad` 该在版本库里）。
- 不要改模型目录名；不要为了「以防万一」把 24 种语言都下。
- 不要并行下多个模型；一次一个，下完报体积。
- 不要把用户的真实路径、显卡型号、账号信息写进仓库文件或提交信息。
- 失败就把报错原文贴给用户，不要悄悄重试很多遍。

### 5. 显存不够 / 磁盘不够怎么办

- 显存紧张**不是靠换模型解决**：先按 `AGENTS.md` 第 3 节把 `--align-batch-seconds` 调到 5，
  还不行用 `--align-device cpu`，并先告诉用户会明显变慢。
- 磁盘真的不够：只下识别模型 + `--no-align`（省掉对齐模型），或只保留用户真正要用的那一种语言。
- 万不得已要换更小的识别模型：`--model <目录>` 可以指向任意 CT2 格式目录
  （`config.json` / `model.bin` / `tokenizer.json` / `vocabulary.json`），
  **但要先告诉用户识别质量会明显下降**，尤其是专有名词。
