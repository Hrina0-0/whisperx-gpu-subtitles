# PROMPT_INSTALL.md —— 提示词：让 AI 助手把运行环境装好

**怎么用**：把下面「提示词正文」整段复制，发给能跑终端的 AI 助手
（MiniMax Code、Claude Code、Cursor、Codex 等）；或者直接说「按仓库根目录的 `PROMPT_INSTALL.md` 做」。

为什么用提示词而不是脚本：仓库自带的 `scripts/setup_env.ps1` 只在 Windows 能跑，
还假设你的 Python 就在 PATH 里、路径没有空格和中文。提示词让 AI 先看清你这台机器的实际情况再动手，
Linux / macOS / 权限受限 / 路径带中文都能自己绕过去。

只想下模型（环境已经装好）用 [`PROMPT_MODELS.md`](PROMPT_MODELS.md)；要跑完整流程用 [`AGENTS.md`](AGENTS.md)。

---

## 提示词正文（从这里开始复制）

你要替用户把 <https://github.com/Hrina0-0/whisperx-gpu-subtitles> 这个仓库的运行环境装好。
它是一个命令行字幕工具（从视频音轨识别说话内容，产出带词级时间戳的 SRT）。
仓库里**只有代码和文档，没有虚拟环境、没有模型**。

仓库已经下载并解压在：<仓库根目录>。如果还没下载，先问用户想放哪个目录，
**不要放进系统临时目录**；下载方式二选一：
Release 页面的 `Source code (zip)`（<https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest>）或 `git clone`。

**你能自己跑的就自己跑**，不要把一长串命令甩给用户；跑不了就把卡在哪一步、缺什么、报错的原文说清楚。

### 0. 先探测，把结果报给用户，再动手

- 操作系统与版本
- Python 版本：`python --version`（实测环境是 3.13；3.11 / 3.12 没测过）
- 有没有 NVIDIA 显卡：`nvidia-smi`（看驱动是否正常、显存总量多少；**不要把显卡型号写进任何仓库文件**）
- 空闲磁盘：Windows `Get-PSDrive C | Select-Object Used,Free`；Linux / macOS `df -h .`
- 能不能连上 PyPI 和 `download.pytorch.org`（慢的话见第 3 节）

### 1. 按探测结果决定怎么装

| 探测结果 | 做法 |
|---|---|
| NVIDIA 显卡 + 驱动正常 | 装 GPU 版 torch（走 `requirements-torch.txt`，cu128 专用 index） |
| 没有 NVIDIA 显卡 | 这个项目是为 CUDA 显卡写的。**先告诉用户**：可以装 CPU 版 torch 试，但会慢到不实用；用户明确接受再装，装完跑的时候加 `--align-device cpu` |
| Python 不是 3.13 | 先按 3.13 试；某个包版本装不上再放宽 `requirements.txt` 里对应那一行——**复制一份到临时目录再改，不要改仓库里的文件** |
| 磁盘空闲 < 20GB | 告诉用户缺多少（venv 约 5.4GB，模型另算；合计明细见 `README.md` 的「空间占用」），让用户决定清盘还是换目录 |
| Linux / macOS | 完全可以装，命令见第 3 节；只是仓库自带的 `.ps1` 脚本不能用 |

### 2. 建虚拟环境（位置有讲究）

虚拟环境**建在 `<仓库根>/asr/.venv`**：仓库里的 `asr/sub.ps1` 写死了这个路径。

```bash
# Windows
python -m venv asr\.venv
# Linux / macOS
python -m venv asr/.venv
```

不想放这里也可以，但那就**不要用 `asr/sub.ps1`**，改成直接调 `<venv>/bin/python asr/transcribe.py ...`（Windows 是 `<venv>\Scripts\python.exe`）。

不要用系统 Python 直接装，不要 `pip install --user`。

### 3. 装依赖（顺序不能反）

```bash
# Windows 把 asr/.venv/bin/python 换成 asr\.venv\Scripts\python.exe
<py> -m pip install --upgrade pip
<py> -m pip install -r requirements-torch.txt   # torch / torchaudio / torchvision（cu128）
<py> -m pip install -r requirements.txt         # 其余依赖，版本钉死
```

- 第二步走的是 `https://download.pytorch.org/whl/cu128`，**这一步不能换国内镜像**，否则会装成 CPU 版。
- 其余两步慢的话可以加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。
- 装成 CPU 版的症状：跑起来报 `Torch not compiled with CUDA enabled` → 重装第二步。
- **不需要另装 ffmpeg**：`asr/transcribe.py` 会用 `imageio_ffmpeg` 自带的那个。
- 想用仓库脚本代替上面三步（仅 Windows）：
  `.\scripts\setup_env.ps1 -SkipModels`。
  如果报「在此系统上禁止运行脚本」，用
  `powershell -ExecutionPolicy Bypass -File .\scripts\setup_env.ps1 -SkipModels`，
  或者干脆按上面三条手动跑。

### 4. 验收（必须做，把输出贴给用户）

```bash
<py> -c "import torch, ctranslate2, faster_whisper, whisperx; print(torch.__version__, torch.cuda.is_available())"
<py> asr/transcribe.py --help
```

- `torch.cuda.is_available()` 应该是 `True`（除非用户明确接受 CPU）。
- `--help` 能正常打印，说明主程序和它的模块都能导入。
- 这一步**还没有模型**，所以还不能真正出字幕——模型交给 `PROMPT_MODELS.md`。

### 5. 不要做这些

- 不要改仓库里的代码文件；放宽依赖版本就复制一份到临时目录。
- 不要把 `asr/.venv/`、`asr/models/` 提交进 git 或上传。
- 不要并行装东西，一次一步。
- 不要顺手「清理」用户机器上的东西；要删先问。
- 失败就把报错原文贴给用户，不要悄悄重试很多遍。
- 不要把用户的真实路径、显卡型号、账号信息写进仓库文件或提交信息。

### 6. 装完这样报给用户

- 操作系统 / Python 版本 / torch 版本 / `torch.cuda.is_available()` 的结果
- 显存总量（`nvidia-smi` 里的显存数字即可）
- 剩余磁盘
- 下一步：模型还没下，说明还要下多少（见 `PROMPT_MODELS.md`），问用户要处理哪种语言的视频

### 7. 常见卡点

| 现象 | 原因 | 处理 |
|---|---|---|
| `Torch not compiled with CUDA enabled` | 装成了 CPU 版 torch | 重装 `requirements-torch.txt` |
| 装依赖报 numpy / pandas / opencv 版本不存在 | Python 小版本不同 | 放宽 `requirements.txt` 里对应那一行（改临时副本） |
| `nvidia-smi` 找不到 | 没有 NVIDIA 显卡或驱动没装 | 按第 1 节「没有 NVIDIA 显卡」处理 |
| `sub.ps1` 报「找不到虚拟环境」 | venv 不在 `asr/.venv` | 把 venv 建到 `asr/.venv`，或改成直接调 python |
| 路径里的中文 / 日文 / 韩文文件名报错 | 命令行编码问题 | 用 Python 遍历目录定位文件，或把路径写进清单文件用 `asr/batch_run.py` 跑，别手打非 ASCII 参数 |
