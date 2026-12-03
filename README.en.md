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

> Note: `AGENTS.md`, `PROMPT.md` and `asr/README.md` are written in Chinese. The prompt further down this page is the English version of `PROMPT.md`.

## Download

- **Releases (recommended)**: <https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest> -> `Source code (zip)` at the bottom of the page; unzip it anywhere
- Or `git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git`
- The repo contains **code and docs only**: no virtual environment, no models. After unzipping, run `scripts/setup_env.ps1` (or `scripts/fetch_models.py`) once to install the environment and the models

## Disk space (work it out before you download)

The repository itself is small (63 files, about 6 MB unpacked, about 5 MB as a zip). **The environment and the models are what take space**; every number below is measured (1 GB = 1024 MB):

| Item | Size | Notes |
|---|---|---|
| Repository (unpacked) | about 6 MB | code and docs only |
| Virtual environment `asr/.venv/` | about 5.4 GB | torch 2.8 + cu128 is the bulk; installed once |
| Recognition model `large-v3-turbo` | about 1.5 GB | **required**, one multilingual model |
| Alignment model - English | about 0.35 GB | for word-level timestamps, one per language |
| Alignment model - Japanese / Chinese / Korean | about 1.2 GB each | same; skip the languages you do not need |
| Bundled `asr/models/silero-vad/` | about 5.6 MB | already in the repo, nothing to download |

**Totals by use case** (environment + models):

| What you want | What to install / download | Total |
|---|---|---|
| Just get the environment ready, models later | venv | **about 5.4 GB** |
| Rough text only (run with `--no-align`) | venv + recognition model | **about 6.9 GB** |
| One language - English | venv + recognition + en | **about 7.3 GB** |
| One language - ja / zh / ko | venv + recognition + that language | **about 8.1 GB** |
| Two languages - English + one of ja/zh/ko | venv + recognition + two aligners | **about 8.5 GB** |
| All four (ja + zh + en + ko) | venv + recognition + four aligners | **about 10.8 GB** |

A few small extras show up at runtime; nothing to plan for:

- `*.asr.json` recognition cache: tens to hundreds of KB per video (20 KB measured on a 90 s sample).
- `asr_cache_*/`: only if you store caches with `--dump-asr-dir`, same order of magnitude.
- **One trap**: if an alignment model is not pre-fetched with `scripts/fetch_models.py`, `asr/aligner.py` downloads a copy into `asr/models/hf_cache/`, so the same model occupies space twice (an extra 0.35-1.2 GB). Fetch the models first.
- During installation pip caches the wheels; `pip cache purge` clears them afterwards.

That is where the "free disk >= 20 GB" in the next section comes from: all four languages are about 10.8 GB, plus headroom for temporary files and caches during installation.

## Let an AI assistant install it for you (recommended)

This is a command-line tool. If you would rather not type commands, **copy the whole block below and send it to your AI assistant** (MiniMax Code, Claude Code, Cursor, Codex - anything that can run a terminal), then add the path to your video. It will download the repo, install the environment, fetch only the models you need, run your first video, verify the result and report back.
The same content is stored in [`PROMPT.md`](PROMPT.md) (Chinese) if you prefer to hand over a file.

```text
Please install and run this subtitle tool on my computer: https://github.com/Hrina0-0/whisperx-gpu-subtitles
It is a command-line tool that turns a video with speech into an SRT subtitle file with word-level timestamps.

I do not know the command line, so please do everything yourself and do not dump a long list of commands on me.
If something really cannot be done, tell me exactly which step blocked you, what is missing, and the raw error text.

### What you should do (in this order)

1. Download: ask me which directory I want it in; do not use a system temp directory.
   Use Source code (zip) from the Releases page (https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest) or git clone.
2. Install the environment: first probe my OS, Python, whether an NVIDIA GPU is present, and free disk space, then decide how to install.
   Create the virtual environment at <repo root>/asr/.venv.
3. Fetch models: ask me which languages my videos are in, whether I want word-level timestamps, and how much disk I am willing to give, then download only what is needed.
4. Run the first video: one task at a time, never in parallel.
5. Verify and report: use the "tell me when you are done" format below.

### Ask me these three things first (ask if missing, never guess)

- The full path of the video. If the path does not exist, ask me; do not pick another video yourself.
- The language. If I know it, use --lang ja|ko|zh|en; if not, use --lang auto.
  Do not infer the language from the video title - titles and audio tracks often disagree.
- The target subtitle file. If the same directory already contains a subtitle that I did not produce with this tool
  (especially a file name containing "Chinese subtitles", "translation", "subtitles" and the like), stop and ask me,
  or write to a different directory with --out. Never overwrite a subtitle I made myself.

### My machine may not qualify (tell me before you act)

- No NVIDIA GPU, or a broken driver: this tool is written for CUDA GPUs.
  A CPU build can be tried, but it is too slow to be practical - install it only if I explicitly agree.
- Less than 20 GB of free disk: tell me how much is missing and let me decide whether to clean up or pick another directory.
- Python is not 3.13: try 3.13 first; if one package version will not install, copy requirements.txt to a temp directory and relax that line there.
  Do not edit files inside the repository.
- Linux / macOS: fully installable, but the .ps1 scripts in the repo cannot run - call <venv>/bin/python asr/transcribe.py directly instead.
- Not enough VRAM: first lower --align-batch-seconds to 5; if that is still not enough use --align-device cpu, and tell me it will be noticeably slower.

### Disk space: report first, download after I agree

| Item | Size |
|---|---|
| Repository (unpacked) | about 6 MB |
| Virtual environment asr/.venv/ | about 5.4 GB |
| Recognition model large-v3-turbo (required) | about 1.5 GB |
| Alignment model - English | about 0.35 GB |
| Alignment model - Japanese / Chinese / Korean | about 1.2 GB each |

Totals: environment only about 5.4 GB; rough text only (run with --no-align) about 6.9 GB;
one language about 7.3-8.1 GB; two languages about 8.5 GB; all four about 10.8 GB.
Before you start downloading, tell me the total download size and how much free disk I have.

### The repository docs are authoritative

After downloading, read <repo root>/AGENTS.md first - it is the complete operating manual for you
(environment checks, installation, the real parameter table, verification, common errors, what not to do).
If this prompt and AGENTS.md disagree, AGENTS.md wins.

### Run the first video (parameters: see asr/transcribe.py --help)

Windows:

cd <repo root>\asr
.\sub.ps1 "<my video path>" --lang <language> --out "<output dir>" --dump-asr "<output dir>\asr.json" --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10

Linux / macOS (no sub.ps1, same parameters):

<repo root>/asr/.venv/bin/python <repo root>/asr/transcribe.py "<my video path>" --lang <language> --out "<output dir>" --dump-asr "<output dir>/asr.json" --cpu-threads 4 --priority below --gpu-duty 0.7 --align-batch-seconds 10

Also export the raw ASR result to asr.json - the verification step needs it.

### Verify (always, do not just say "done")

Windows:

& "<repo root>\asr\.venv\Scripts\python.exe" "<repo root>\test\check_output.py" "<output dir>"
& "<repo root>\asr\.venv\Scripts\python.exe" "<repo root>\test\measure_restart_lag.py" "<output dir>"

Linux / macOS:

<repo root>/asr/.venv/bin/python <repo root>/test/check_output.py "<output dir>"
<repo root>/asr/.venv/bin/python <repo root>/test/measure_restart_lag.py "<output dir>"

Both scripts read asr.json and subtitle.srt from the same directory.
Then spot-check 3-5 cues by hand: is the text what is actually said in the video, do the start/end times fall inside speech;
time codes must not overlap, must not go backwards, and must not have zero-length entries.

### Tell me when you are done

- Full path of the SRT, the detected language, number of cues
- The 3 spot-checked cues (text + start/end)
- The output of check_output.py and measure_restart_lag.py
- Actual wall time and VRAM use (the numbers from nvidia-smi)
- Anything you did not verify

### Do not do these

- Do not run several recognition jobs in parallel; do not start other heavy work while the main job runs.
- Do not commit or upload asr/.venv/, asr/models/, asr_cache_*/, *.asr.json or logs.
- Do not rename asr/models/large-v3-turbo/.
- Do not write my real paths, GPU model or account details into repository files or commit messages.
- Do not re-run when the target subtitle already exists and its timing is fine - a re-run costs a full GPU pass.
- Do not delete things on my machine "to tidy up"; ask first.
- If something fails, paste the raw error to me instead of silently retrying many times.
```

[`AGENTS.md`](AGENTS.md) in the repository root is the complete operating manual for the AI assistant: check the environment, install, run one video and verify, handle common errors, and what not to do (no parallel jobs, never commit models or the virtual environment, never overwrite the user's own subtitle files). The prompt above tells the assistant to read that manual first, so you do not have to care about the details.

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
| Cross-platform | Windows / macOS / Linux, complete | the `asr/` core is cross-platform; `sub.ps1` / `cleanup.ps1` / `scripts/setup_env.ps1` are Windows only |

Note: the WhisperX bundled with Subtitle Edit is a CPU-only package (`asr/README.md` records what we observed: adding `--device cuda` fails in the VAD stage with `Torch not compiled with CUDA enabled`); this project runs the same WhisperX code with CUDA torch directly on the GPU.

Conclusion: the two are not alternatives. This project "gets the timeline right and produces files in batch"; Subtitle Edit does "manual polish, translation, format conversion".

The row about whether Subtitle Edit handles long-silence drift is based on the post-processing list in its public documentation (no mechanism for re-anchoring after long silences is mentioned); it is not an official denial.

Sources (consulted 2026-12): [Speech to Text docs](https://niksedk.github.io/subtitleedit-avalonia/features/speech-to-text.html), [seconv command line docs](http://subtitleedit.github.io/subtitleedit/reference/command-line.html), [GitHub repository](https://github.com/SubtitleEdit/subtitleedit).

---

## Installation

The repository contains code and docs only: **no virtual environment, no models** (except `asr/models/silero-vad`).

```powershell
# PowerShell 7, in the repository root
.\scripts\setup_env.ps1                 # create asr\.venv + install deps + download models
.\scripts\setup_env.ps1 -Lang ja,ko     # only the alignment models for these languages
.\scripts\setup_env.ps1 -SkipModels     # environment only
```

It does four things: `python -m venv asr\.venv` -> install `requirements-torch.txt` (torch cu128) -> install `requirements.txt` (everything else, pinned) -> run `scripts/fetch_models.py`.

If you prefer not to use the script, do it by hand (the `asr/` core is cross-platform, so this works on Linux / macOS too):

```bash
python -m venv asr/.venv
asr/.venv/bin/python -m pip install -r requirements-torch.txt
asr/.venv/bin/python -m pip install -r requirements.txt
asr/.venv/bin/python scripts/fetch_models.py --lang ja,zh,en,ko
```

Configuration the author tested: Windows 10/11, Python 3.13, CUDA 12.8, an NVIDIA GPU with 8 GB VRAM (recommendations in the next section). Dependency versions are pinned to that environment; `numpy 2.5.2` / `pandas 3.1.0` / `opencv-python 5.0.0.93` are all fairly new - if a different Python minor version refuses to install them, relax that one line in `requirements.txt` first.

If you would rather not type commands, or the `.ps1` scripts do not run on your system (Linux / macOS): send the prompt from the previous section (or [`PROMPT.md`](PROMPT.md), Chinese) to an AI assistant - it turns the steps above into "probe first, then decide, then verify" and does not depend on Windows.

## Recommended configuration and runtime footprint

| Item | Recommendation | Notes |
|---|---|---|
| GPU | NVIDIA, >= 8 GB VRAM, CUDA 12.x | Recognition and alignment both run on the GPU. With less VRAM: lower `--align-batch-seconds` from 10 to 5, or move alignment to the CPU with `--align-device cpu` (much slower) |
| RAM | 16 GB or more recommended | Lower configurations were not tested |
| Disk | >= 20 GB free | venv about 5.4 GB, recognition model about 1.5 GB, alignment model 0.35-1.2 GB per language; all four languages about 10.8 GB, see "Disk space" above |
| OS | Windows 10 / 11 | The `asr/` core is cross-platform, but `asr/sub.ps1`, `cleanup.ps1` and `scripts/setup_env.ps1` run on Windows only; on Linux / macOS create the venv by hand and call `asr/transcribe.py` directly |
| Python | 3.13 (tested) | 3.11 / 3.12 were not tested; if a package will not install, relax that line in `requirements.txt` |

Runtime footprint (self-measured by the author on an 8 GB VRAM class machine; it will differ on other hardware, for reference only):

- **VRAM**: both recognition and alignment use VRAM. Alignment batches by audio seconds (`--align-batch-seconds`, 10 recommended); wav2vec2-large attention is O(T^2), so a 40 s batch eats 7-8 GB and an 8 GB card OOMs. The code returns cached blocks to the driver every few windows and settles at 1-2 GB.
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
- `asr/sub.ps1`, `cleanup.ps1` and `scripts/setup_env.ps1` run on Windows only.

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
| Smaller alignment batches | `--align-batch-seconds 10` (default 16). wav2vec2-large attention is O(T^2), so a 40 s batch blows up 8 GB of VRAM; with other VRAM-hungry programs running it is tighter still, and then every batch OOMs, splits in half and retries, which can stretch alignment from 48 seconds to 10 minutes |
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
│   ├── setup_env.ps1         create venv + install deps + download models
│   ├── fetch_models.py       download models on demand
│   └── sync_from_work.py     copy whitelisted files from a working directory into this repo
├── test/                     development probes and comparison scripts (*.py only)
├── cleanup.ps1               cache cleanup
├── AGENTS.md                 operating manual for AI assistants (Chinese)
├── PROMPT.md                 one-click prompt to paste to an AI assistant (Chinese)
├── requirements.txt          pinned dependency versions
├── requirements-torch.txt    torch (cu128 index)
├── THIRD_PARTY_NOTICES.md    dependency and model licenses
├── LICENSE
├── README.md                 Chinese README
└── README.en.md              this file
```

> The historical `ocr/` (PP-OCR hard-subtitle recognition) and `tools/` (hard-subtitle detection + Gemini translation) were both removed: the first did not work well enough in practice, the second depended on the author's local Chrome and Gemini UI. The repository now does speech subtitles only.
