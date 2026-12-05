#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sync the publishable whitelist from a working copy into this repository.

The repository never contains models, virtualenvs, ASR caches or evidence
files, so this script copies only the files that are meant to be published.

Usage:
    python scripts/sync_from_work.py --src D:/path/to/whisperx-gpu
    python scripts/sync_from_work.py --src D:/path/to/whisperx-gpu --prune
    python scripts/sync_from_work.py --src D:/path/to/whisperx-gpu --dry-run

* --src is required on purpose: no machine specific path is baked in here.
* The script is idempotent and never writes into --src.
* --prune deletes files that are no longer part of the whitelist, but only
  inside test/ and asr/models/silero-vad/.
* README.md and asr/README.md are repository owned: they carry the release
  download path, the AI assistant instructions and the scrubbed hardware
  details, so they are deliberately kept out of the whitelist and are never
  overwritten by a sync.

NOTE (2026-12)
    The publish repository now carries two engine fixes that are NOT yet in the
    working copy:
      * asr/aligner.py    - the alignment cache is now released as soon as it
                            grows more than 300 MiB above the model baseline
                            (was: every 8 windows, which was too late and let
                            the whole-card peak reach 6 GB on an 8 GB card).
      * asr/transcribe.py - the recognition model is released from VRAM before
                            alignment starts.
    Both files are in ASR_FILES, so a sync copies the WORKING COPY versions
    over them and silently reverts those fixes. Back-port them to the working
    copy first, or drop the two files from ASR_FILES.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT_FILES = ["cleanup.ps1"]           # README.md is repo owned, see REPO_OWNED

ASR_FILES = [
    "asr/transcribe.py",
    "asr/timeline.py",
    "asr/aligner.py",
    "asr/vad.py",
    "asr/subtitle_writer.py",
    "asr/batch_run.py",
    "asr/sub.ps1",
]                                      # asr/README.md is repo owned, see REPO_OWNED

TEST_EXCLUDE = {"verify_batch.py"}       # needs tools/validate_srt.py, not published
TEST_DIR = "test"                        # *.py only
SILERO_DIR = "asr/models/silero-vad"     # vendored VAD, minus junk

# Files that belong to the repository itself and are never copied or pruned.
# The two READMEs are edited in the repository (release download path, AI
# assistant instructions, scrubbed hardware details) and must survive a sync.
REPO_OWNED = {
    "asr/models/silero-vad/LICENSE",
    "README.md",
    "asr/README.md",
}

JUNK_SUFFIXES = {".bak", ".pyc"}
JUNK_DIR_NAMES = {"__pycache__"}


def is_junk(path: Path) -> bool:
    if path.suffix.lower() in JUNK_SUFFIXES:
        return True
    return any(part in JUNK_DIR_NAMES for part in path.parts)


def collect(src: Path) -> list[Path]:
    """Return whitelisted source files as paths relative to src."""
    rel: list[Path] = []

    for name in ROOT_FILES + ASR_FILES:
        p = src / name
        if not p.is_file():
            raise SystemExit("[error] missing source file: %s" % p)
        rel.append(Path(name))

    for base, pattern in ((SILERO_DIR, "**/*"),):
        root = src / base
        if not root.is_dir():
            raise SystemExit("[error] missing source dir: %s" % root)
        for p in sorted(root.glob(pattern)):
            if p.is_file() and not is_junk(p):
                rel.append(p.relative_to(src))

    tdir = src / TEST_DIR
    if not tdir.is_dir():
        raise SystemExit("[error] missing source dir: %s" % tdir)
    for p in sorted(tdir.glob("*.py")):
        if p.name in TEST_EXCLUDE:
            continue
        rel.append(p.relative_to(src))

    return rel


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--src", required=True,
                    help="working copy root, e.g. D:/whisperx-gpu")
    ap.add_argument("--dst",
                    default=str(Path(__file__).resolve().parent.parent),
                    help="repository root (default: parent of scripts/)")
    ap.add_argument("--prune", action="store_true",
                    help="delete files in --dst that are not in the whitelist")
    ap.add_argument("--dry-run", action="store_true",
                    help="only print what would be copied")
    args = ap.parse_args()

    src = Path(args.src).resolve()
    dst = Path(args.dst).resolve()
    if not src.is_dir():
        raise SystemExit("[error] --src is not a directory: %s" % src)
    if src == dst:
        raise SystemExit("[error] --src and --dst must differ")

    files = collect(src)

    if args.dry_run:
        for rel in files:
            print("copy %s" % rel.as_posix())
        print("[dry-run] %d files" % len(files))
        return 0

    total = 0
    for rel in files:
        s = src / rel
        d = dst / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
        total += d.stat().st_size
    print("[ok] copied %d files, %.1f KB -> %s" % (len(files), total / 1024.0, dst))

    if args.prune:
        keep = {rel.as_posix() for rel in files} | REPO_OWNED
        removed = 0
        for base in (TEST_DIR, SILERO_DIR):
            root = dst / base
            if not root.is_dir():
                continue
            for p in sorted(root.rglob("*")):
                if not p.is_file():
                    continue
                rel_posix = p.relative_to(dst).as_posix()
                if rel_posix in keep:
                    continue
                p.unlink()
                removed += 1
                print("prune %s" % rel_posix)
        print("[ok] pruned %d files" % removed)

    lic = dst / SILERO_DIR / "LICENSE"
    if not lic.is_file():
        print("[warn] asr/models/silero-vad/LICENSE is missing; restore it from "
              "https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
