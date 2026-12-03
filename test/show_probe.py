#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""打印 ffprobe JSON 的关键信息。"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
f = d.get("format", {})
print(f"时长 {float(f.get('duration', 0)):.2f}s   大小 {int(f.get('size', 0)) / 1048576:.1f} MB")
for s in d.get("streams", []):
    t = s.get("codec_type")
    if t == "video":
        print(f"视频 {s.get('width')}x{s.get('height')} {s.get('r_frame_rate')} fps {s.get('codec_name')}")
    elif t == "audio":
        print(f"音频 {s.get('codec_name')} {s.get('sample_rate')}Hz {s.get('channels')}ch")
subs = [s.get("codec_name") for s in d.get("streams", []) if s.get("codec_type") == "subtitle"]
print("字幕轨:", subs or "无")
