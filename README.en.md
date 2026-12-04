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
- The repo contains **code and docs only**: no virtual environment, no models. After unzipping, run `scripts/setup_env.ps1` (or `scripts/fetch_models.py`) once to install the environment and the models

## Disk space (work it out before you download)

The repository itself is small (64 files, about 6 MB unpacked, about 5 MB as a zip). **The environment and the models are what take space**; every number below is measured (1 GB = 1024 MB):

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

This is a command-line tool. If you would rather not type commands, **copy the whole block below and send it to your AI assistant** (MiniMax Code, Claude Code, Cursor, Codex - anything that can run a terminal).
It will ask you only two things: which directory to install into, and which video to process. It asks for your consent before installing the environment and the models, detects the spoken language from your video itself and then fetches only that one alignment model; before it starts processing it reads [`WORKFLOW.md`](WORKFLOW.md) (the processing workflow manual, Chinese) in the repository, stays silent while it works, and reports back once, after the result has been verified. It opens no windows in between.
The same content is stored in [`PROMPT.md`](PROMPT.md) (Chinese) if you prefer to hand over a file.

```text
Please install and run this subtitle tool on my computer: https://github.com/Hrina0-0/whisperx-gpu-subtitles
It is a command-line tool that turns a video with speech into an SRT subtitle file with word-level timestamps.

I do not know the command line, so please do everything yourself and do not dump a long list of commands on me.
This time I only want to answer two things: which directory to install into, and which video to process. Do not ask me anything else.
If something really cannot be done, tell me exactly which step blocked you, what is missing, and the raw error text.

### Procedure (follow it strictly, do not skip steps)

Step 0 - do nothing at all right now
- Do not open any window, dialog or browser; do not open any GUI.
- Do not download anything: no clone, no pip install, no models.
- Read-only probes are fine (python --version, nvidia-smi, how much disk space is free), but do not write any file.

Step 1 - ask me exactly one question: the install directory
- Ask me: "Which directory do you want this tool installed in?" (you may suggest a default, e.g. D:\whisperx-gpu-subtitles)
- Until I answer, do not download, install or write files.
- Do not use a system temp directory.

Step 2 - clone the repository into the directory I named
- git clone https://github.com/Hrina0-0/whisperx-gpu-subtitles.git
  (without git, unpack Source code (zip) from the Releases page:
  https://github.com/Hrina0-0/whisperx-gpu-subtitles/releases/latest)
- After cloning, read <repo root>/AGENTS.md first - that is the full operating manual written for you
  (parameter tables, error handling, verification scripts). It is in Chinese.
- Then remember that the repository root also contains WORKFLOW.md (the processing workflow manual):
  **you must read it in full before you start processing any video**. The hard rules of the processing stage
  (which entry point is the only one allowed, which parameters must not be touched, the acceptance criteria,
  what the report must contain) are all in that file. It is in Chinese too.
- In AGENTS.md, the "confirm three things before starting" items **language** and **target file** do not apply this time:
  the language is detected automatically (--lang auto) and the output always goes to <repo root>\out\,
  so nothing next to my video is touched. Everything else still follows AGENTS.md.

Step 3 - ask me for the video path
- Ask me: "Which video should I process? Give me the full path (you can give several)."
- If the path does not exist, tell me; do not pick a different video yourself.
- Do not ask me for the language, and do not guess it from the video title - you will detect it from the audio.
- If two videos have the same file name (in different directories), tell me now so we can agree on output names
  and avoid overwriting each other later.

Step 4 - ask me whether to install (you must wait for my yes)
- First run read-only probes: Python version, whether there is an NVIDIA GPU, how much disk space is free.
- Then ask me only this one sentence (fill in the numbers from the actual situation):
  "I will now install the environment and the models, which will take about 7.3-8.1 GB of disk space
  (virtual environment about 5.4 GB + recognition model about 1.5 GB + one word-level forced-alignment model about 0.35-1.2 GB),
  and the spoken language will be detected automatically. Do you agree?"
- Also tell me how much disk space is free.
- Also tell me one more thing (no answer needed): the language is detected from my video, and only the alignment model
  for the detected language is downloaded; if detection fails, all four (Japanese / Chinese / English / Korean) are
  downloaded instead, which is at most about 2.7 GB more.
- Until I explicitly agree, do not install the environment and do not download models.

Step 5 - install the environment and the recognition model, detect the language, then fetch only that one alignment model (after I agree)
5.1 Environment only, no models (about 5.4 GB)
- Windows (PowerShell 7): from the repository root run
  .\scripts\setup_env.ps1 -SkipModels
  It creates asr\.venv and installs the dependencies; -SkipModels tells it not to download models in this step.
- Only Windows PowerShell 5.1, or Linux / macOS: .ps1 cannot be used, so install the environment manually
  as described in AGENTS.md section 2:
  python -m venv asr/.venv
  asr/.venv/bin/python -m pip install -r requirements-torch.txt
  asr/.venv/bin/python -m pip install -r requirements.txt

5.2 Recognition model only (about 1.5 GB)
- <repo root>\asr\.venv\Scripts\python.exe scripts\fetch_models.py --asr-only
  (Linux / macOS: asr/.venv/bin/python scripts/fetch_models.py --asr-only)
- If the download is very slow, add --endpoint https://hf-mirror.com.

5.3 Detect the language from the first video (do not ask me)
- First find ffmpeg (it ships with the environment):
  & "<repo root>\asr\.venv\Scripts\python.exe" -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
- Cut 60 seconds of audio starting at about 1/3 of the first video (read the duration from the Duration line that ffmpeg -i prints; if that fails, start at 00:00:30):
  & "<the ffmpeg.exe you found>" -ss <seconds at 1/3> -t 60 -i "<first video>" -vn -ac 1 -ar 16000 "<repo root>\out\_probe\probe.wav"
- Run recognition on this short clip only to read the language (--no-align is mandatory here, the alignment model is not downloaded yet):
  & "<repo root>\asr\.venv\Scripts\python.exe" "<repo root>\asr\transcribe.py" "<repo root>\out\_probe\probe.wav" --lang auto --no-align --out "<repo root>\out\_probe"
- Read this line it prints: [asr] 自动识别语言：xx（0.xx） - xx is the language code.
- This step only detects the language; the subtitles it produces are not the result. When done, delete <repo root>\out\_probe\ (you created that directory yourself).
- If this clip does not yield a language (nothing recognized, or an error), try again at 1/2 and 2/3, at most 3 attempts.
- If all 3 attempts fail: download all four alignment models instead (scripts\fetch_models.py --lang ja,zh,en,ko, about 2.7 GB more),
  do not ask me, and say so in the final report.

5.4 Fetch only that one alignment model (about 0.35-1.2 GB)
- <repo root>\asr\.venv\Scripts\python.exe scripts\fetch_models.py --lang <detected language>
- If the detected language is not one of ja / zh / en / ko, fetch_models.py simply errors out.
  In that case do not download any model; tell me "this video's language has no built-in alignment model",
  and later produce rough subtitles with --no-align as described in WORKFLOW.md section 5.

5.5 Confirm these exist after installation
- asr/.venv
- asr/models/large-v3-turbo/model.bin (recognition model)
- asr/models/<alignment model directory>/config.json (look the directory name up with scripts\fetch_models.py --list)
- asr/models/silero-vad/hubconf.py (the VAD ships with the repository, no download needed)
- You can run pip cache purge afterwards to clear the install cache.

Step 6 - read the workflow manual first, then process silently (do not ask me anything in this step)
- **Read <repo root>/WORKFLOW.md in full first**, then follow it. It holds the hard rules of the processing stage
  and is more detailed than this prompt; it does not contradict the general instructions in AGENTS.md, and where the two
  disagree during processing, WORKFLOW.md wins.
- Run the command it gives in section 3: write the video paths into a list file (UTF-8, one full path per line,
  lines starting with # are comments), run asr/batch_run.py serially, and keep all output in <repo root>\out\.
- Run one job at a time, never in parallel; do not start other heavy work while the main job is running.
- Do not report progress, do not ask questions, do not open windows. If something is missing, handle it yourself per AGENTS.md and WORKFLOW.md.
- If one video fails: write down the raw error text, continue with the next one, and tell me everything at the end.

Step 7 - verify (mandatory after processing; do not just report "done")
- Run test\check_output.py and test\measure_restart_lag.py as described in WORKFLOW.md section 7,
  **paste the complete raw output of both scripts to me**, and check it line by line against the four red lines it lists;
  if any of them is hit, you may not say the job is done.
- Also spot-check 3-5 subtitle entries: is the text really what is said in that part of the video, do the start and end
  times fall inside a region where someone is speaking; time codes must not overlap, must not go backwards,
  and there must be no zero-length entry.

Step 8 - one single report
- Report everything listed in WORKFLOW.md section 8: for each video the SRT path, the detected language and the number of entries;
  the complete raw output of both scripts; the line "语音区间 N 段，字幕 M 条"; 3 spot-checked subtitle entries;
  the actual elapsed time and VRAM usage; which alignment model you actually downloaded or added;
  which videos failed and the raw error text; the parts you did not verify; and the output of git status --short run in the repository root.

### My machine may not qualify (tell me first, then act)
- No NVIDIA GPU, or the driver is broken: this tool is written for CUDA GPUs.
  You may try a CPU build, but it will be too slow to be useful, so install it only if I explicitly agree.
- Less than 20 GB of free disk space: tell me how much is missing and let me decide whether to clean up or pick another directory.
- Python is not 3.13: try 3.13 first; if some package version will not install, copy requirements.txt to a temp directory
  and relax that one line there - do not modify the files in the repository.
- Not enough VRAM: first lower --align-batch-seconds to 5, and if that is still not enough use --align-device cpu,
  and tell me first that it will be noticeably slower.

### Do not do these
- Between step 0 and step 4 do not download anything, do not install anything, do not open any window.
- Do not ask me for the language (detect it yourself), do not ask me where the output goes (it is always <repo root>\out),
  and do not ask me about other parameters.
- Do not process the whole video just to detect the language - use only the 60-second clip.
- Do not write your own recognition script, do not assemble the SRT yourself, do not compute time codes yourself
  (the reason and the only allowed entry point are in WORKFLOW.md section 1).
- Do not modify any file in the repository; if a package is missing, copy requirements to a temp directory and relax that line there.
- Do not run several recognition jobs in parallel.
- Do not commit or upload asr/.venv/, asr/models/, out/, asr_cache_*/, *.asr.json or logs.
- Do not rename the directory asr/models/large-v3-turbo/.
- Do not write my real paths, GPU model or account information into repository files or commit messages.
- If the target subtitle already exists and its timeline is fine, do not re-run it - re-running means another full pass over the GPU, which is expensive.
- Do not delete things on my machine "to tidy up"; ask first (the out\_probe\ directory you created yourself is the exception).
- If something fails, paste the raw error text to me; do not silently retry many times.
```

[`AGENTS.md`](AGENTS.md) in the repository root is the complete operating manual for the AI assistant: check the environment, install, run one video and verify, handle common errors, and what not to do (no parallel jobs, never commit models or the virtual environment, never overwrite the user's own subtitle files). [`WORKFLOW.md`](WORKFLOW.md) is the workflow manual for the processing stage: which entry point is the only one allowed, which parameters must not be touched, the hard acceptance criteria and what the report must contain. The prompt above tells the assistant to read both first, so you do not have to care about the details.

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
├── WORKFLOW.md              processing-stage workflow manual for AI assistants (Chinese)
├── requirements.txt          pinned dependency versions
├── requirements-torch.txt    torch (cu128 index)
├── THIRD_PARTY_NOTICES.md    dependency and model licenses
├── LICENSE
├── README.md                 Chinese README
└── README.en.md              this file
```

> The historical `ocr/` (PP-OCR hard-subtitle recognition) and `tools/` (hard-subtitle detection + Gemini translation) were both removed: the first did not work well enough in practice, the second depended on the author's local Chrome and Gemini UI. The repository now does speech subtitles only.
