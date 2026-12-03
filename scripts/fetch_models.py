#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download the models this workflow needs (they are not stored in git).

Run this once before the first transcription:

    python scripts/fetch_models.py --lang ja,zh,en,ko
    python scripts/fetch_models.py --asr-only
    python scripts/fetch_models.py --list
    python scripts/fetch_models.py --lang zh --endpoint https://hf-mirror.com

Resulting layout (relative to the repository root):

    asr/models/large-v3-turbo/      Whisper large-v3-turbo in CT2 format (ASR)
    asr/models/<model basename>/    one wav2vec2 CTC model per language (alignment)
    asr/models/silero-vad/          vendored in the repository, never downloaded

Why the ASR directory name is fixed: asr/transcribe.py looks for
asr/models/large-v3-turbo and exits with an error when it is missing; it never
downloads anything by itself.  Alignment models behave differently: when the
local directory is missing, asr/aligner.py falls back to an automatic
HuggingFace download, which is slow and lands in asr/models/hf_cache.

Only the files this workflow actually loads are fetched.  The upstream repos
also carry training leftovers (optimizer.pt), Flax / TensorFlow weights and a
duplicate pytorch_model.bin next to model.safetensors; skipping them saves
about 6.6 GB on the default four-language install (12.0 GB -> 5.4 GB).
"""
from __future__ import annotations

import argparse
import ast
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "asr" / "models"
ALIGNER = ROOT / "asr" / "aligner.py"

# faster-whisper's own mapping for "large-v3-turbo" (faster_whisper/utils.py
# _MODELS), i.e. the CT2 conversion this workflow was tested with.
ASR_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
ASR_DIR = "large-v3-turbo"
ASR_MARKER = "model.bin"
ALIGN_MARKER = "config.json"

# Files that live in the upstream repos but are never loaded by this workflow.
IGNORE_PATTERNS = [
    "optimizer.pt",          # training state (korean repo: 2.4 GB)
    "flax_model.msgpack",    # Flax weights (japanese / chinese: 1.2 GB each)
    "tf_model.h5",           # TensorFlow weights (english: 0.4 GB)
    "*.msgpack",
    "*.h5",
    "rng_state.pth",
    "scaler.pt",
    "scheduler.pt",
    "training_args.bin",
    "trainer_state.json",
]

# DEFAULT_ALIGN_MODEL_NAMES in asr/aligner.py maps a few languages to a
# torchaudio bundle name instead of a HuggingFace repo id.  The local directory
# name must stay the bundle name, because that is what aligner.py looks for;
# only the download source has to be spelled out here.
REPO_OVERRIDES = {
    # verified: the local copy's config.json says
    # _name_or_path = "facebook/wav2vec2-base-960h"
    "WAV2VEC2_ASR_BASE_960H": "facebook/wav2vec2-base-960h",
}

DEFAULT_LANGS = "ja,zh,en,ko"


def read_align_map() -> dict:
    """Read DEFAULT_ALIGN_MODEL_NAMES from asr/aligner.py without importing it.

    Importing aligner.py pulls in numpy (and torch for the model loading part),
    so the table is parsed with ast instead.  Reading the source keeps this
    script in sync with the code rather than duplicating the table.
    """
    if not ALIGNER.is_file():
        raise SystemExit("[error] %s not found" % ALIGNER)
    tree = ast.parse(ALIGNER.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "DEFAULT_ALIGN_MODEL_NAMES":
                value = ast.literal_eval(node.value)
                if not isinstance(value, dict):
                    raise SystemExit("[error] DEFAULT_ALIGN_MODEL_NAMES is not a dict")
                return value
    raise SystemExit("[error] DEFAULT_ALIGN_MODEL_NAMES not found in %s" % ALIGNER)


def plan(langs: list[str]) -> list[tuple[str, str, str, str, str]]:
    """Return [(kind, lang, repo, dir_name, marker)] for the requested languages."""
    items = [("asr", "-", ASR_REPO, ASR_DIR, ASR_MARKER)]
    amap = read_align_map()
    for lang in langs:
        name = amap.get(lang)
        if name is None:
            raise SystemExit(
                "[error] no default alignment model for %r; see "
                "DEFAULT_ALIGN_MODEL_NAMES in asr/aligner.py" % lang
            )
        repo = name if "/" in name else REPO_OVERRIDES.get(name)
        if repo is None:
            print(
                "[warn] %s: %r is not a HuggingFace repo id and has no known "
                "override; put the model under asr/models/%s yourself or pass "
                "--align-model-dir" % (lang, name, name),
                file=sys.stderr,
            )
            continue
        items.append(("align", lang, repo, name.split("/")[-1], ALIGN_MARKER))
    return items


def ignore_patterns(repo: str) -> list[str]:
    """Patterns to skip when downloading this repo.

    Besides the fixed junk list, drop pytorch_model.bin when the repo also ships
    model.safetensors: transformers prefers safetensors, so the .bin would be a
    duplicate download (korean 1.2 GB, english 0.4 GB).
    """
    ignore = list(IGNORE_PATTERNS)
    try:
        from huggingface_hub import HfApi

        if "model.safetensors" in HfApi().list_repo_files(repo):
            ignore.append("pytorch_model.bin")
    except Exception as exc:  # listing failed; keep going, just less efficient
        print(
            "[warn] could not list files of %s (%s); a duplicate "
            "pytorch_model.bin may be fetched" % (repo, exc),
            file=sys.stderr,
        )
    return ignore


def ensure(repo: str, target: Path, marker: str, force: bool) -> None:
    rel = target.relative_to(ROOT).as_posix()
    if target.is_dir() and (target / marker).exists() and not force:
        print("[skip] %s already present" % rel)
        return
    print("[get ] %s -> %s" % (repo, rel))
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        raise SystemExit(
            "[error] huggingface_hub is not installed; run: pip install -r requirements.txt"
        )
    target.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=repo, local_dir=str(target),
                      ignore_patterns=ignore_patterns(repo))
    if not (target / marker).exists():
        raise SystemExit("[error] %s missing after downloading %s" % (marker, repo))


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--lang", default=DEFAULT_LANGS,
                    help="comma separated languages for alignment models (default: %s)" % DEFAULT_LANGS)
    ap.add_argument("--asr-only", action="store_true",
                    help="download only the Whisper large-v3-turbo CT2 model")
    ap.add_argument("--list", action="store_true",
                    help="print what would be downloaded and exit")
    ap.add_argument("--force", action="store_true",
                    help="re-download even when the target already exists")
    ap.add_argument("--endpoint", default="",
                    help="optional HuggingFace endpoint, e.g. https://hf-mirror.com")
    args = ap.parse_args()

    if args.endpoint:
        os.environ["HF_ENDPOINT"] = args.endpoint

    langs = [] if args.asr_only else [s.strip() for s in args.lang.split(",") if s.strip()]
    items = plan(langs)

    if args.list:
        for kind, lang, repo, dir_name, _marker in items:
            print("%-5s %-3s %-52s -> asr/models/%s" % (kind, lang, repo, dir_name))
        return 0

    for _kind, _lang, repo, dir_name, marker in items:
        ensure(repo, MODELS_DIR / dir_name, marker, args.force)

    if not (MODELS_DIR / "silero-vad" / "hubconf.py").is_file():
        print("[warn] asr/models/silero-vad is missing; VAD falls back to the "
              "slow path (or needs a network download)", file=sys.stderr)

    print("[ok] models ready under %s" % MODELS_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
