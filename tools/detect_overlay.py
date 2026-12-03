#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Detect free-positioned overlay subtitles in a screen recording.

detect_subtitle.py assumes the subtitle sits in a fixed horizontal band.  That
does not hold for every edit: a DTM tutorial zooms the DAW screen and drops
the subtitle wherever the spoken line points at, so the text jumps between
y=450 and y=1030.  This tool therefore walks the whole frame, keeps only
glyphs that are as big as a subtitle (the DAW user interface text is 10-20 px
tall, a subtitle glyph is 50-80 px), drops an optional rectangle (the
top-left label badge), tracks the surviving text runs over time and groups
runs that live at the same time into one subtitle.

Output is the same segments.json schema as detect_subtitle.py, so
build_srt.py can consume it directly.

Usage:
    python detect_overlay.py --video in.mp4 --out work --prefix w4 \
        --fps 5 --exclude 0,0,900,300
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect_subtitle as ds


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def in_box(box, excl):
    """True when the component lies inside the excluded rectangle."""
    x, y, w, h = box
    if not excl:
        return False
    x0, y0, x1, y1 = excl
    return x >= x0 and y >= y0 and x + w <= x1 and y + h <= y1


def median_h(boxes):
    if not boxes:
        return 10.0
    hs = sorted(b[3] for b in boxes)
    return float(hs[len(hs) // 2])


def frame_chains(frame, args, width):
    """Text runs of one frame, badge removed."""
    wm = ds.white_mask(frame, args.bright, args.neutral)
    boxes = ds.glyph_components(wm, args.min_h, args.max_h, args.min_w,
                                args.max_w, args.min_area, args.fill_lo,
                                args.fill_hi)
    body = [b for b in boxes if not in_box(b, args.exclude)]
    gap = max(2.0, args.gap_mul * median_h(body))
    return ds.chain_groups(body, gap, args.min_comps, args.max_chain_frac,
                           width)


def badge_boxes(frame, args):
    """Large white components inside the badge rectangle."""
    wm = ds.white_mask(frame, args.bright, args.neutral)
    boxes = ds.glyph_components(wm, args.min_h, args.max_h, args.min_w,
                                args.max_w, args.min_area, args.fill_lo,
                                args.fill_hi)
    out = []
    for b in boxes:
        x, y, w, h = b
        if args.exclude and x >= args.exclude[0] and y >= args.exclude[1] \
                and x + w <= args.exclude[2] and y + h <= args.exclude[3]:
            out.append(b)
    return out


def body_boxes(frame, args):
    """Large white components outside the badge rectangle."""
    wm = ds.white_mask(frame, args.bright, args.neutral)
    boxes = ds.glyph_components(wm, args.min_h, args.max_h, args.min_w,
                                args.max_w, args.min_area, args.fill_lo,
                                args.fill_hi)
    return [b for b in boxes if not in_box(b, args.exclude)]


def group_tracks(tracks, fps, min_line_dur, min_cov, max_vgap):
    """Union runs that live at the same time and belong to one text block."""
    keep = []
    for tr in tracks:
        span = tr["last"] - tr["start"] + 1
        if span / fps < min_line_dur:
            continue
        if tr["n_active"] / float(max(1, tr["n_span"])) < min_cov:
            continue
        keep.append(tr)
    parent = list(range(len(keep)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a

    for i in range(len(keep)):
        for j in range(i + 1, len(keep)):
            a, b = keep[i], keep[j]
            if a["start"] > b["last"] or b["start"] > a["last"]:
                continue
            ya0 = min(c[1] for c in a["comps"])
            ya1 = max(c[1] + c[3] for c in a["comps"])
            yb0 = min(c[1] for c in b["comps"])
            yb1 = max(c[1] + c[3] for c in b["comps"])
            gap = max(yb0 - ya1, ya0 - yb1)
            if gap <= max_vgap:
                union(i, j)

    groups = {}
    for i, tr in enumerate(keep):
        groups.setdefault(find(i), []).append(tr)
    out = []
    for members in groups.values():
        start = min(m["start"] for m in members)
        last = max(m["last"] for m in members)
        out.append({"start": start, "last": last, "members": members})
    out.sort(key=lambda g: g["start"])
    return out


def render_block(frame, boxes, pad=6):
    """White ink of the given components on a black canvas."""
    if not boxes:
        return None
    wm = ds.white_mask(frame, 235, 26)
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    sub = wm[y0:y1, x0:x1]
    out = np.zeros((sub.shape[0], sub.shape[1], 3), np.uint8)
    out[sub > 0] = (255, 255, 255)
    if pad:
        out = cv2.copyMakeBorder(out, pad, pad, pad, pad,
                                 cv2.BORDER_CONSTANT, value=(0, 0, 0))
    return out


def stack(images, gap=8):
    """Stack blocks vertically on a black canvas, left aligned."""
    images = [im for im in images if im is not None and im.size]
    if not images:
        return None
    w = max(im.shape[1] for im in images)
    h = sum(im.shape[0] for im in images) + gap * (len(images) - 1)
    canvas = np.zeros((h, w, 3), np.uint8)
    y = 0
    for im in images:
        canvas[y:y + im.shape[0], 0:im.shape[1]] = im
        y += im.shape[0] + gap
    return canvas


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--prefix", default="sub")
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--exclude", default=None,
                    help="x0,y0,x1,y1 rectangle of the label badge to skip")
    ap.add_argument("--bright", type=int, default=235)
    ap.add_argument("--neutral", type=int, default=26)
    ap.add_argument("--min-h", type=int, default=28)
    ap.add_argument("--max-h", type=int, default=95)
    ap.add_argument("--min-w", type=int, default=1)
    ap.add_argument("--max-w", type=int, default=160)
    ap.add_argument("--min-area", type=int, default=60)
    ap.add_argument("--fill-lo", type=float, default=0.05)
    ap.add_argument("--fill-hi", type=float, default=0.92)
    ap.add_argument("--gap-mul", type=float, default=0.8)
    ap.add_argument("--min-comps", type=int, default=2)
    ap.add_argument("--max-chain-frac", type=float, default=0.92)
    ap.add_argument("--match-th", type=float, default=0.55)
    ap.add_argument("--merge-score", type=float, default=0.80)
    ap.add_argument("--merge-gap", type=float, default=3.0)
    ap.add_argument("--gap", type=float, default=0.4)
    ap.add_argument("--min-line-dur", type=float, default=0.8)
    ap.add_argument("--min-cov", type=float, default=0.60)
    ap.add_argument("--max-vgap", type=float, default=170.0)
    ap.add_argument("--min-dur", type=float, default=0.6)
    ap.add_argument("--label-crop", action="store_true",
                    help="stack the badge above the subtitle in every crop")
    ap.add_argument("--no-crops", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    if args.exclude:
        args.exclude = tuple(int(v) for v in args.exclude.split(","))
    else:
        args.exclude = None

    ffmpeg = ds.find_ffmpeg(args.ffmpeg)
    info = ds.probe(ffmpeg, args.video)
    W, H = info["width"], info["height"]
    if not W:
        raise SystemExit("could not probe %s" % args.video)
    print("[probe] %dx%d fps=%.3f dur=%.2fs"
          % (W, H, info["fps"], info["duration"]), file=sys.stderr)

    chain_list = []
    for frame in ds.iter_frames(ffmpeg, args.video, (0, 0, W, H), args.fps):
        chain_list.append(frame_chains(frame, args, W))
    if not chain_list:
        raise SystemExit("no frames decoded")
    print("[frames] %d" % len(chain_list), file=sys.stderr)

    tracks = ds.track_lines(chain_list, args.fps, args.match_th, args.gap)
    tracks = ds.merge_similar_tracks(tracks, args.merge_score, args.merge_gap,
                                      args.fps)
    groups = group_tracks(tracks, args.fps, args.min_line_dur, args.min_cov,
                          args.max_vgap)

    segs = []
    for g in groups:
        a = g["start"] / args.fps
        b = (g["last"] + 1) / args.fps
        if b - a < args.min_dur:
            continue
        boxes = []
        for m in g["members"]:
            boxes.extend(m["comps"])
        segs.append({"start": round(a, 3), "end": round(b, 3),
                     "boxes": boxes})
    segs.sort(key=lambda s: s["start"])
    # two text blocks that live at the same time belong to one subtitle
    merged = []
    for seg in segs:
        if merged and abs(merged[-1]["start"] - seg["start"]) < 0.3 \
                and abs(merged[-1]["end"] - seg["end"]) < 0.3:
            merged[-1]["boxes"] = merged[-1]["boxes"] + seg["boxes"]
            merged[-1]["end"] = max(merged[-1]["end"], seg["end"])
            merged[-1]["start"] = min(merged[-1]["start"], seg["start"])
        else:
            merged.append(seg)
    segs = merged
    print("[segments] %d" % len(segs), file=sys.stderr)

    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.video)),
                                       "_detect")
    os.makedirs(out_dir, exist_ok=True)

    records = []
    for idx, seg in enumerate(segs):
        name = "%s_%03d" % (args.prefix, idx + 1)
        bx = [min(b[0] for b in seg["boxes"]), min(b[1] for b in seg["boxes"]),
              max(b[0] + b[2] for b in seg["boxes"]),
              max(b[1] + b[3] for b in seg["boxes"])]
        rec = {"name": name, "start": seg["start"], "end": seg["end"],
               "duration": round(seg["end"] - seg["start"], 3), "box": bx}
        records.append(rec)

    if not args.no_crops:
        crops = os.path.join(out_dir, "crops")
        os.makedirs(crops, exist_ok=True)
        wanted = {}
        for rec in records:
            mid = (rec["start"] + rec["end"]) / 2.0
            wanted[int(round(mid * args.fps))] = rec
        for idx, frame in enumerate(ds.iter_frames(ffmpeg, args.video,
                                                   (0, 0, W, H), args.fps)):
            rec = wanted.get(idx)
            if rec is None:
                continue
            blocks = []
            if args.label_crop and args.exclude:
                badge = badge_boxes(frame, args)
                bimg = render_block(frame, badge)
                if bimg is not None:
                    blocks.append(bimg)
            bx = rec["box"]
            sub = [b for b in body_boxes(frame, args)
                   if bx[0] - 30 <= b[0] and b[0] <= bx[2] + 30
                   and bx[1] - 30 <= b[1] and b[1] <= bx[3] + 30]
            simg = render_block(frame, sub)
            if simg is not None:
                blocks.append(simg)
            canvas = stack(blocks)
            if canvas is None:
                continue
            fname = "%s.png" % rec["name"]
            cv2.imwrite(os.path.join(crops, fname), canvas[:, :, ::-1])
            rec["crop"] = os.path.join(crops, fname)

    payload = {"video": os.path.abspath(args.video),
               "width": W, "height": H, "fps": args.fps,
               "duration": round(info["duration"], 3),
               "mode": "overlay",
               "segments": records}
    with open(os.path.join(out_dir, "segments.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
