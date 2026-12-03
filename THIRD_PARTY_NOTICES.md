# Third-party notices

This repository contains only source code and documentation.  Runtime
dependencies and models are **not** redistributed here: dependencies are
installed from PyPI (`requirements.txt` / `requirements-torch.txt`) and models
are downloaded by `scripts/fetch_models.py` from their original authors.

The one exception is `asr/models/silero-vad/` (about 5.7 MB): a vendored copy of
the parts of [silero-vad](https://github.com/snakers4/silero-vad) that the VAD
fast path needs, including the upstream MIT `LICENSE` in the same directory.
The copy contains `src/silero_vad/sequence_vad.py`, taken from silero-vad
PR #784 as stated in that file's header, plus the v6 ONNX / JIT model files.

## Python dependencies

Versions are the ones this workflow was tested with.  Licences were read from
the installed distributions' own metadata (`pip show` and the `METADATA` file
of each `*.dist-info`), not from memory.

| Package | Version | Licence | Read from |
|---|---|---|---|
| torch | 2.8.0+cu128 | BSD-3-Clause | `License:` + classifier |
| torchaudio | 2.8.0+cu128 | BSD | classifier `OSI Approved :: BSD License` |
| torchvision | 0.23.0 | BSD | `License:` |
| whisperx | 3.8.6 | BSD-2-Clause | `License:` |
| ctranslate2 | 4.8.4 | MIT | `License:` |
| faster-whisper | 1.2.1 | MIT | `License:` + classifier |
| transformers | 4.57.6 | Apache-2.0 | `License:` + classifier |
| onnxruntime | 1.30.0 | MIT | `License:` + classifier |
| huggingface-hub | 0.36.2 | Apache-2.0 | `License:` + classifier |
| numpy | 2.5.2 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `License-Expression:` |
| av | 18.1.0 | BSD-3-Clause | `License-Expression:` |
| imageio-ffmpeg | 0.7.0 | BSD-2-Clause | `License:` + classifier |
| nltk | 3.10.3 | Apache-2.0 | `License:` + classifier |
| opencv-python | 5.0.0.93 | Apache-2.0 | `License:` + classifier |
| pandas | 3.1.0 | BSD-3-Clause | `License-Expression:` |
| pillow | 13.0.0 | MIT-CMU | `License-Expression:` |
| safetensors | 0.8.0 | Apache-2.0 | classifier |
| tokenizers | 0.22.2 | Apache-2.0 | classifier |

`imageio-ffmpeg` ships its own ffmpeg build; ffmpeg itself is not redistributed
by this repository.

## Models (downloaded by the user, not redistributed)

| Local directory | Source | Licence | Read from |
|---|---|---|---|
| `asr/models/large-v3-turbo` | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | MIT | model card `license: mit` |
| `asr/models/wav2vec2-large-xlsr-korean` | `kresnik/wav2vec2-large-xlsr-korean` | Apache-2.0 | model card `license: apache-2.0` |
| `asr/models/wav2vec2-large-xlsr-53-japanese` | `jonatasgrosman/wav2vec2-large-xlsr-53-japanese` | Apache-2.0 | model card `license: apache-2.0` |
| `asr/models/wav2vec2-large-xlsr-53-chinese-zh-cn` | `jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn` | Apache-2.0 | model card `license: apache-2.0` |
| `asr/models/WAV2VEC2_ASR_BASE_960H` | `facebook/wav2vec2-base-960h` | Apache-2.0 | model card `license: apache-2.0` |
| `asr/models/silero-vad` (vendored) | [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT | upstream `LICENSE` in the same directory |

`DEFAULT_ALIGN_MODEL_NAMES` in `asr/aligner.py` lists more languages.  Those
models are not shipped here either; check the licence on the corresponding
HuggingFace model card before using them.

The Whisper large-v3-turbo weights originate from OpenAI's Whisper models, which
are distributed under the MIT licence.
