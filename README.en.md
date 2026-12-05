# Subtitle Toolbox

> **中文版：[README.md](README.md)** — this page is the English translation of the Chinese README.

Recognize speech from **audio** and produce SRT subtitles with word-level timestamps.

| | [`asr/`](asr/README.md) |
|---|---|
| What it does | Recognizes speech from **audio** |
| Use it for | Videos with people speaking |
| Engines | ctranslate2 + wav2vec2 |
| Environment | `asr/.venv` (torch 2.8 + cu128) |
| Models | `asr/models/` (not in the repo, downloaded on demand, see below) |

Models and the environment live only under `asr/`; the repository contains no translation or hard-subtitle detection tools.

> Note: `AGENTS.md`, `PROMPT.md`, `WORKFLOW.md` and `asr/README.md` are written in Chinese. The prompt further down this page is the English version of `PROMPT.md`.

## Download

- **Releases (recommended)**: <https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest> -> `Source code (zip)` at the bottom of the page; unzip it anywhere
- Or `git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git`
- The repo contains **code and docs only**: no virtual environment, no models. After unzipping, run `scripts/setup_env.ps1` (Linux / macOS: `scripts/setup_env.sh`) once to install the environment and the recognition model

## Disk space (work it out before you download)

The repository itself is small (64 files, about 6 MB unpacked, about 5 MB as a zip). **The environment and the models are what take space**; every number below is measured (1 GB = 1024 MB):

| Item | Size | Notes |
|---|---|---|
| Repository (unpacked) | about 6 MB | code and docs only |
| Virtual environment `asr/.venv/` | about 8.0 GB | torch 2.8 + cu128 is the bulk; installed once. Of that, `torch/lib/*.lib` (23 files) and `torch/include` are about 2.7 GB and are only needed to compile C++ extensions, not at run time, so they can be deleted if disk space is tight |
| Recognition model `large-v3-turbo` | about 1.5 GB | **required**, one multilingual model |
| Alignment model - English | about 0.35 GB | for word-level timestamps, one per language |
| Alignment model - Japanese / Chinese / Korean | about 1.2 GB each | same; skip the languages you do not need |
| Bundled `asr/models/silero-vad/` | about 5.6 MB | already in the repo, nothing to download |

**Totals by use case** (environment + models):

| What you want | What to install / download | Total |
|---|---|---|
| Just get the environment ready, models later | venv | **about 8.0 GB** |
| Rough text only (run with `--no-align`) | venv + recognition model | **about 9.5 GB** |
| One language - English | venv + recognition + en | **about 9.9 GB** |
| One language - ja / zh / ko | venv + recognition + that language | **about 10.7 GB** |
| Two languages - English + one of ja/zh/ko | venv + recognition + two aligners | **about 11.1 GB** |
| All four (ja + zh + en + ko) | venv + recognition + four aligners | **about 13.5 GB** |

A few small extras show up at runtime; nothing to plan for:

- `*.asr.json` recognition cache: tens to hundreds of KB per video (20 KB measured on a 90 s sample).
- `asr_cache_*/`: only if you store caches with `--dump-asr-dir`, same order of magnitude.
- **One trap**: if an alignment model is not pre-fetched with `scripts/fetch_models.py`, `asr/aligner.py` downloads a copy into `asr/models/hf_cache/`, so the same model occupies space twice (an extra 0.35-1.2 GB). Fetch the models first.
- During installation pip caches the wheels (the prompt's mirror commands all pass `--no-cache-dir`, so nothing is cached).
  `pip cache purge` clears the **machine-wide** pip cache and would also wipe the cache of your other projects, so do not run it unless disk space is tight.

That is where the "free disk >= 25 GB" in the next section comes from: all four languages are about 13.5 GB, plus the temporary space needed while torch installs (about 3.5 GB of wheels), which peaks at about 17 GB, and then headroom for caches and everyday use; one language only is far more comfortable.

## Let an AI assistant install it for you (recommended)

This is a command-line tool. If you would rather not type commands, **copy the whole block below and send it to your AI assistant** (MiniMax Code, Claude Code, Cursor, Codex - anything that can run a terminal).
It will ask you only two things: which directory to install into, and which video to process - nothing else. Before it installs the environment and the models it tells you roughly how much disk space and time that will take and then simply starts (it does not wait for your approval); it uses Chinese mirrors first for the environment and the models (the official sources are too slow to be usable) and falls back to the official sources only if a mirror is unreachable, detects the spoken language from your video itself and then fetches only that one alignment model; it follows [`WORKFLOW.md`](WORKFLOW.md) (the execution note, Chinese) in the repository, stays silent while it works, and reports back once, after the result has been verified. It opens no windows in between. If something really cannot be done, it tells you exactly which step blocked it, what is missing and the raw error text.
The same content is stored in [`PROMPT.md`](PROMPT.md) (Chinese) if you prefer to hand over a file.

```text
Please install and run this subtitle tool on my computer: https://github.com/Hrina0-0/whisperx-gpu-subtitles
It is a command-line tool that turns a video with speech into an SRT subtitle file with word-level timestamps.

I do not know the command line, so please do everything yourself and do not dump a long list of commands on me.
This time I only want to answer two things: which directory to install into, and which video to process. Do not ask me anything else.
If something really cannot be done, tell me exactly which step blocked you, what is missing, and the raw error text.
For the concrete steps, follow WORKFLOW.md in the repository (the workflow manual).
```

[`WORKFLOW.md`](WORKFLOW.md) in the repository root is the execution note for the AI assistant - it is short and only states what the assistant has to judge. The concrete steps live in code: `scripts/setup_env.ps1` installs the environment, `scripts/run.ps1` processes the video and verifies the result automatically. [`AGENTS.md`](AGENTS.md) is for AI assistants **changing the code in this repository**: how the timeline works, the parameter table, the VRAM strategies and the acceptance criteria.

## Positioning

1. **The timeline is anchored to VAD onsets, not to Whisper's attention timestamps.** After a long silence, the maximum subtitle lag at a restart dropped from +4.61 s to +0.24 s (self-measured, numbers below).
2. **Recognize once, re-layout as often as you like; fixing words never moves timestamps.** The recognition result can be cached as `*.asr.json`, so changing line width or line count does not require another GPU pass; word-level corrections only replace text, not a single timestamp.
3. **It is upstream of Subtitle Edit, not a replacement.** Drag the SRT into Subtitle Edit to keep polishing, translating and exporting.

## Relationship with Subtitle Edit

[Subtitle Edit](https://github.com/SubtitleEdit/subtitleedit) (MIT) 5.x is already a large toolbox with AI transcription, and its Speech to text menu ships a WhisperX engine (Faster-Whisper + wav2vec2 word-level alignment). So "can do word-level alignment" is not what makes this project different; the differences are:

| Dimension | Subtitle Edit 5.x | This project |
|---|---|---|
| Role | Editor + format Swiss army knife | Unattended production line |
| Speech recognition | Yes, GUI menu (Whisper.cpp / cuBLAS / Vulkan / Faster Whisper XXL / CTranslate2 / Const-me / OpenAI Whisper / WhisperX ...) | Yes, command line only |
| Unattended CLI | `seconv` is a converter (380+ formats, OCR, translation, offset / fps / fix-common-errors ...); speech recognition is not in its capability list, it is a GUI menu | Drop in a list, come back to SRTs |
| Batch | Batch mode (GUI, several files at once, results stored next to the video) | Serial list + `--skip-existing` resume + CPU / GPU throttling |
| Timeline | Engine timestamps + generic post-processing (adjust timings from waveform peaks; the quality report flags overlaps / non-speech lines / duplicate lines / sparse text) | Timeline anchored to VAD, plus a drift self-check (reports "drift" and "nothing was recognized here" separately) |
| Line breaking | Merge short lines / Split long lines / Auto-balance / Beautify time codes / CPS column (based on text and time codes) | On word-level timestamps, per language (CJK words are not split in the middle, fragments merge by particle direction, no gap while someone is speaking) |
| Manual polish | Strong: waveform view, bookmarks, Multiple Replace rules can be saved | No UI; relies on cross-checking with an independent engine + a word-level rule table (zero timestamp movement) + cached diff regression |
| Formats / OCR / translation | 380+ formats, several OCR engines, several translation backends | srt / vtt / txt / tsv / json / aud only, no OCR, no translation |
| Cross-platform | Windows / macOS / Linux, complete | the `asr/` core is cross-platform; `sub.ps1` / `cleanup.ps1` / `scripts/setup_env.ps1` / `scripts/run.ps1` are Windows only; on Linux / macOS use `scripts/setup_env.sh` and `python3 scripts/run.py` |

Note: the WhisperX bundled with Subtitle Edit is a CPU-only package (`asr/README.md` records what we observed: adding `--device cuda` fails in the VAD stage with `Torch not compiled with CUDA enabled`); this project runs the same WhisperX code with CUDA torch directly on the GPU.

Conclusion: the two are not alternatives. This project "gets the timeline right and produces files in batch"; Subtitle Edit does "manual polish, translation, format conversion".

The row about whether Subtitle Edit handles long-silence drift is based on the post-processing list in its public documentation (no mechanism for re-anchoring after long silences is mentioned); it is not an official denial.

Sources (consulted 2026-12): [Speech to Text docs](https://niksedk.github.io/subtitleedit-avalonia/features/speech-to-text.html), [seconv command line docs](http://subtitleedit.github.io/subtitleedit/reference/command-line.html), [GitHub repository](https://github.com/SubtitleEdit/subtitleedit).

---

## Installation

The repository contains code and docs only: **no virtual environment, no models** (except `asr/models/silero-vad`).

```powershell
# PowerShell, in the repository root
.\scripts\setup_env.ps1                 # create asr\.venv + install deps + fetch the recognition model
.\scripts\setup_env.ps1 -Lang ja,ko     # also fetch the ja and ko alignment models
.\scripts\setup_env.ps1 -SkipModels     # environment only
.\scripts\setup_env.ps1 -Official       # official sources first (by default the mirrors are tried first, official as fallback)
```

Linux / macOS:

```bash
bash scripts/setup_env.sh
```

The script does this on its own: find Python 3.13 (stop with a clear message if it is missing) -> check the GPU and the free disk space (stop if less than 25 GB) -> create `asr\.venv` -> install `requirements-torch.txt` (torch cu128) and `requirements.txt` -> check that torch can see CUDA -> fetch the recognition model.
By default it tries the **China mirrors first** (PyTorch Nanjing University, PyPI Aliyun, models hf-mirror) and falls back to the official sources automatically; `-Official` reverses the order.
By default it fetches **only the recognition model** (about 1.5 GB); the alignment model is added later, once `scripts/run.ps1` has detected the language.
Switching sources does not require editing any file in the repository - the `--index-url` line inside `requirements-torch.txt` overrides the command line, so the script removes it and passes the source on the command line instead.

Then process the video:

```powershell
.\scripts\run.ps1 "D:\your_video.mp4"
```

`run.ps1` detects the language itself, fetches that one alignment model, processes the video, runs the acceptance checks and prints a `[report]` section (subtitle path, language, cue count, elapsed time, VRAM peak, self-check verdict, three sample cues). Quote that section to the user as is.

If you prefer not to use the script, do it by hand (the `asr/` core is cross-platform, so this works on Linux / macOS too):

```bash
python3.13 -m venv asr/.venv
asr/.venv/bin/python -m pip install -r requirements-torch.txt
asr/.venv/bin/python -m pip install -r requirements.txt
asr/.venv/bin/python scripts/fetch_models.py --lang ja,zh,en,ko
```

Configuration the author tested: Windows 10/11, Python 3.13, CUDA 12.8, an NVIDIA GPU with 8 GB VRAM (recommendations in the next section). Dependency versions are pinned to that environment; `numpy 2.5.2` / `pandas 3.1.0` / `opencv-python 5.0.0.93` are all fairly new - if a different Python minor version refuses to install them, relax that one line in `requirements.txt` first.

If you would rather not type commands, or the `.ps1` scripts do not run on your system (Linux / macOS): send the prompt from the previous section (or [`PROMPT.md`](PROMPT.md), Chinese) to an AI assistant - it turns the steps above into "probe first, then decide, then verify" and does not depend on Windows.

## Recommended configuration and runtime footprint

| Item | Recommendation | Notes |
|---|---|---|
| GPU | NVIDIA, >= 8 GB VRAM, CUDA 12.x | Recognition and alignment both run on the GPU. `scripts/run.ps1` uses the **two-pass run** by default (first `--no-align` recognition only, then `--use-asr-dir` alignment only); on an 8 GB card the measured whole-card peak is about 3.1 GB and a single pass works too. With less VRAM: move alignment to the CPU with `--align-device cpu` (measured: it had not finished after 13 minutes, so it is a last resort). `--align-batch-seconds` is a no-op with the default `--align-batch 1`, so lowering it does not reduce VRAM |
| RAM | 16 GB or more recommended | Lower configurations were not tested |
| Disk | >= 25 GB free | venv about 8.0 GB, recognition model about 1.5 GB, alignment model 0.35-1.2 GB per language; all four languages about 13.5 GB, see "Disk space" above |
| OS | Windows 10 / 11 | The `asr/` core is cross-platform, but `asr/sub.ps1`, `cleanup.ps1`, `scripts/setup_env.ps1` and `scripts/run.ps1` run on Windows only; on Linux / macOS use `scripts/setup_env.sh` and `python3 scripts/run.py` |
| Python | 3.13 (tested) | 3.11 / 3.12 were not tested; if a package will not install, relax that line in `requirements.txt` |

Runtime footprint (self-measured by the author on an 8 GB VRAM class machine; it will differ on other hardware, for reference only):

- **VRAM**: the alignment stage is what fills up the GPU - alignment windows have different lengths, so PyTorch's caching allocator keeps one block per size and never gives it back.
  Two defences in the code: the recognition model is released from VRAM before alignment starts (`[mem] 识别模型已从显存释放…`), and cached blocks are handed back to the driver as soon as they exceed the baseline by more than 300 MiB (before, the cache was only cleared every 8 windows, which was too late).
  Measured on a 25-minute video: one pass 215.9 s, whole-card peak 3,121 MiB (before this change the same video peaked at 7.7 GB, triggered VRAM paging and produced no SRT for over 11 minutes).
  The VRAM number is a **whole-card figure** (`nvidia-smi` reports the memory used by the entire card, including the desktop and other programs), so the same machine can differ by several hundred MiB between runs - the `[report]` section prints both the peak and the starting baseline.
  `--align-batch-seconds` only means anything when `--align-batch` is greater than 1, and batched forward passes hit a cuDNN shape pathology
  (0.03 s for one item, 18 s for four), so the default is 1 and tuning it is pointless.
- **CPU**: `--cpu-threads 4` (the default) caps threads and also sets `OMP_NUM_THREADS` / `MKL_NUM_THREADS`; add `--priority below` (also the default) to lower process priority so it does not fight the programs you are using.
- **GPU duty**: `--gpu-duty 0.7` pauses briefly after each block so other programs keep GPU headroom; the default `1.0` means no throttling.
- **Disk IO**: heavy only when models are first loaded; afterwards it is mostly writing the SRT and the `*.asr.json` cache.
- **One job at a time**: for batches use `asr/batch_run.py`, which runs serially; do not start several processes.

## Download models on demand

| Directory | Contents | Size |
|---|---|---|
| `asr/models/large-v3-turbo/` | Whisper large-v3-turbo (CT2 format), for recognition | about 1.5 GB |
| `asr/models/<model name>/` | The wav2vec2 CTC alignment model for that language, 0.35-1.19 GB each | by `--lang` |
| `asr/models/silero-vad/` | VAD fast path, **shipped with the repo** (vendored) | 5.7 MB |

- The recognition model directory name is **fixed** as `large-v3-turbo`: if `asr/transcribe.py` cannot find it, it exits with an error instead of downloading.
- Alignment models are the opposite: a missing one is downloaded from HuggingFace automatically (into `asr/models/hf_cache/`), which is slow and uncontrolled, so pre-fetch with `fetch_models.py`.
- `python scripts/fetch_models.py --list` shows what would be downloaded; `--endpoint https://hf-mirror.com` switches to a mirror; `--force` re-downloads.
- Alignment model directory names come from the repository names in `DEFAULT_ALIGN_MODEL_NAMES` in `asr/aligner.py`; for `en` the script automatically switches torchaudio's `WAV2VEC2_ASR_BASE_960H` to `facebook/wav2vec2-base-960h`.
- The script downloads only the files that will actually be loaded: training leftovers (`optimizer.pt` and friends), Flax / TensorFlow weights, and a `pytorch_model.bin` that duplicates `model.safetensors` are all skipped. The default download for the four languages' **models** (venv not included) therefore drops from about 12.0 GB to about 5.4 GB (saving about 6.6 GB). The trimmed file set is verified: after downloading 360 MB for the English aligner, `asr/aligner.py` finds and loads it normally.

## Platform limitations

- The `asr/` core is cross-platform: process priority uses `SetPriorityClass` on Windows and `os.nice` elsewhere; ffmpeg is injected into PATH by `imageio_ffmpeg`.
- `asr/sub.ps1`, `cleanup.ps1`, `scripts/setup_env.ps1` and `scripts/run.ps1` run on Windows only;
  on Linux / macOS use `scripts/setup_env.sh` and `python3 scripts/run.py`.

## What is not in the repository

- The virtual environment `asr/.venv/`, the models `asr/models/` (except vendored silero-vad), the HF cache `asr/models/hf_cache/`
- ASR caches `asr_cache_*/`, debugging and evidence artifacts `debug/`, temporary audio `tmp_audio/`
- `tools/` (hard-subtitle detection + Gemini translation toolchain) - it depended on the author's local Chrome and Gemini UI, is no longer used, and is not shipped
- `test/` ships only the `*.py` probe scripts, no baseline data (mp4 / png / srt / json); `test/verify_batch.py` depends on `tools/validate_srt.py`, so it is not shipped either
- Any logs

## License

The code in this repository is released under MIT, see [`LICENSE`](LICENSE). Dependency and model licenses were checked one by one, see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md); models are not distributed with the repository.

---

## Running convention: serial by default

**Unless a task explicitly says "parallel is fine", run serially.**

The machine has other work to do; subtitle jobs must not saturate CPU, VRAM or disk IO.

| Convention | What to do |
|---|---|
| One recognition job at a time | Use `asr/batch_run.py` for batches; do not start several processes |
| Cap threads | `--cpu-threads 4`, and set `OMP_NUM_THREADS` / `MKL_NUM_THREADS` |
| Lower process priority | `--priority below` (`BELOW_NORMAL_PRIORITY_CLASS`) |
| Cap GPU duty | `--gpu-duty 0.7`: pause briefly after each block so other programs keep headroom |
| Two passes for long videos | On an 8 GB card with a longer video, `scripts/run.ps1` does this for you: first `--no-align` recognition, then `--use-asr-dir` alignment (pass 2 must pass `--lang` explicitly). If alignment fails you do not have to redo the recognition |
| Do not save VRAM by tuning alignment batches | `--align-batch-seconds` (unset by default, internally 16) is a no-op with the default `--align-batch 1`, so lowering it does not reduce VRAM; use the two-pass run or `--align-device cpu` instead. Batched forward passes hit a cuDNN shape pathology (0.03 s for one item, 18 s for four), so keep `--align-batch` at 1 |
| No other heavy work during long jobs | Diagnostics, frame extraction and comparison experiments wait until the main job finishes |

> A trap we hit: during a batch run we started a "comparison experiment" CPU recognition process and it took over the user's machine. Comparison experiments always go after the main job.

---

## asr/ - speech subtitles

```powershell
cd <repo root>\asr
.\sub.ps1 "D:\your_video.mp4"
```

It produces one SRT; drag it into Subtitle Edit and keep working.

One recognition model (large-v3-turbo) covers all languages, while **alignment models are one per language** (a CTC vocabulary is itself a language table): `DEFAULT_ALIGN_MODEL_NAMES` in `asr/aligner.py` lists 24 languages, and `scripts/fetch_models.py --lang` downloads them on demand. Line width and reading speed follow the language too: ja/zh 25 characters x 1 line, English 42 characters x 2 lines.

The core problem it solved: **after a long silence, the first subtitle of the next sentence used to appear seconds after the voice**. The root cause is that a forced aligner pins the first word of a window to the window start, so it cannot express a long silence inside the window. The current approach trusts only the VAD speech regions for the whole timeline: recognition clips break at silences >= 0.8 s, and a clip's start is anchored to the onset.

Self-measured (11 min 11 s Japanese video, 17 long silences):

| | Old flow | New flow |
|---|---|---|
| Max lag at a restart | +4.61 s | **+0.24 s** |
| Restart points lagging > 1 s | several | **0 / 17** |

It is also 1.4-1.6x faster than the old flow. Details in [`asr/README.md`](asr/README.md) (Chinese).

> **All performance numbers are the author's own measurements**: one Windows 10/11 machine with an 8 GB VRAM class NVIDIA GPU, on Japanese / Korean / Chinese / English tutorial and explainer videos.
> No third-party reproduction; different hardware, different languages, or film dialogue with overlapping speakers and heavy background music will give different results.

---

## Directory layout

```
whisperx-gpu/
├── asr/                      speech subtitles
│   ├── .venv/                torch + ctranslate2 + whisperx (not shipped)
│   ├── models/               large-v3-turbo + per-language alignment models (not shipped)
│   │   └── silero-vad/       VAD fast path (shipped, vendored)
│   ├── transcribe.py         main program
│   ├── timeline.py           timeline
│   ├── aligner.py            batch CTC alignment (custom, replaces whisperx.align)
│   ├── vad.py                VAD backend
│   ├── subtitle_writer.py    line breaking and output
│   ├── batch_run.py          serial batch entry point
│   ├── sub.ps1               one-command wrapper
│   └── README.md             detailed docs (Chinese)
├── scripts/
│   ├── setup_env.ps1         create venv + install deps + fetch models (Windows)
│   ├── setup_env.sh          the same (Linux / macOS)
│   ├── run.py                process a video + self-check + report (standard library only)
│   ├── run.ps1               Windows wrapper around run.py
│   ├── fetch_models.py       download models on demand
│   └── sync_from_work.py     copy whitelisted files from a working directory into this repo
├── test/                     development probes and comparison scripts (*.py only)
├── cleanup.ps1               cache cleanup
├── AGENTS.md                 for AI assistants **changing the code** (how it works, parameter table, VRAM strategies)
├── PROMPT.md                 one-click prompt to paste to an AI assistant (Chinese)
├── WORKFLOW.md               execution note for the AI assistant (short: what to judge + three commands)
├── requirements.txt          pinned dependency versions
├── requirements-torch.txt    torch (cu128 index)
├── THIRD_PARTY_NOTICES.md    dependency and model licenses
├── LICENSE
├── README.md                 Chinese README
└── README.en.md              this file
```

> The historical `ocr/` (PP-OCR hard-subtitle recognition) and `tools/` (hard-subtitle detection + Gemini translation) were both removed: the first did not work well enough in practice, the second depended on the author's local Chrome and Gemini UI. The repository now does speech subtitles only.
