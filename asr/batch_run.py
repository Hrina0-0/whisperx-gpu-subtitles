#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""串行批量出字幕：读一个视频清单，交给 transcribe.main() 一次跑完。

为什么用这个而不是在命令行里列 61 个文件：
命令行传中文长路径容易出各种引号/编码问题，这里走 argv 组装，路径原样进去。

用法：
    python batch_run.py <清单.txt> [其余参数原样传给 transcribe.py]
清单每行一个视频路径（UTF-8，# 开头是注释）。

额外支持一个本脚本专用的开关（放在转发参数里即可）：
    --skip-existing    已经存在同名 .srt 的视频直接跳过（断点续跑用）

例：
    python batch_run.py videos.txt --lang en --name-from-source --out D:\\out --format srt
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import transcribe  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    listing = Path(sys.argv[1]).resolve()
    if not listing.is_file():
        print(f"[batch] 清单不存在：{listing}", file=sys.stderr)
        return 2

    videos: list[str] = []
    for line in listing.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        videos.append(line)
    print(f"[batch] 清单 {listing.name}：{len(videos)} 支视频")
    if not videos:
        print("[batch] 清单是空的", file=sys.stderr)
        return 2

    extra = sys.argv[2:]
    if "--skip-existing" in extra:
        extra = [a for a in extra if a != "--skip-existing"]
        out_dir = None
        if "--out" in extra:
            out_dir = Path(extra[extra.index("--out") + 1])
        kept: list[str] = []
        skipped = 0
        for v in videos:
            stem = Path(v).stem
            hit = False
            if out_dir is not None:
                hit = (out_dir / f"{stem}.srt").exists() or (
                    out_dir / "subtitle.srt"
                ).exists()
            if hit:
                skipped += 1
            else:
                kept.append(v)
        if skipped:
            print(f"[batch] --skip-existing：跳过 {skipped} 支，剩 {len(kept)} 支")
        videos = kept
        if not videos:
            print("[batch] 全部已完成，没有需要跑的", file=sys.stderr)
            return 0

    # 转成 transcribe.py 的命令行
    sys.argv = ["transcribe.py", *videos, *extra]
    return transcribe.main()


if __name__ == "__main__":
    raise SystemExit(main())
