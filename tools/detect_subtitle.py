#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""detect_subtitle.py -- locate burned-in subtitle segments in a video.

How it works
------------
1. probe the video (ffmpeg self-report: size / fps / duration)
2. take a horizontal band (auto-detected or --band y0,y1)
3. sample frames, build a "near-neutral white" mask, keep glyph-like components
4. group the components into horizontal chains -- one chain is one text run
5. track the chains through the frames; a chain whose glyphs stay in the same
   places is the same piece of text
6. keep the tracks that are long and stable enough to be a real subtitle line,
   then read the timeline: every start/end of such a line is a boundary

Two details make this work:

* the components are compared glyph by glyph, not by bounding box -- two
  consecutive subtitles sit in the same rows and have almost the same box, but
  their characters are in different places
* the timeline is driven by the *whole* set of lines: a title line that stays
  identical across a cut does not hide the cut, because the translation line
  under it starts and ends there

Outputs
-------
<out>/segments.json   {"video":..., "band":[y0,y1], "segments":[{name,start,end,...}]}
<out>/crops/<name>.png one screenshot per segment, for the translation step
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

import cv2
import numpy as np

cv2.setNumThreads(2)

def _probe_default_ffmpeg():
    """Locate ffmpeg at runtime: the imageio-ffmpeg wheel first, then PATH."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return ""


DEFAULT_FFMPEG = _probe_default_ffmpeg()


# --------------------------------------------------------------------------
# media helpers
# --------------------------------------------------------------------------
def find_ffmpeg(explicit=None):
    if explicit and os.path.isfile(explicit):
        return explicit
    if DEFAULT_FFMPEG and os.path.isfile(DEFAULT_FFMPEG):
        return DEFAULT_FFMPEG
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise SystemExit("ffmpeg not found; pass --ffmpeg")


def probe(ffmpeg, path):
    """Parse ffmpeg's own self-report for the video geometry."""
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", path],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = out.stdout.decode("utf-8", "replace")
    info = {}
    for m in re.finditer(r"Duration:\s*(\d+):(\d\d):(\d\d)\.(\d\d)", text):
        h, mi, s, cs = (int(x) for x in m.groups())
        info["duration"] = h * 3600 + mi * 60 + s + cs / 100.0
        break
    # the codec id also contains "0x<hex>", so pick the first plausible size
    for m in re.finditer(r"(\d+)x(\d+)", text):
        w, h = int(m.group(1)), int(m.group(2))
        if 16 <= w <= 7680 and 16 <= h <= 4320:
            info["width"] = w
            info["height"] = h
            break
    m = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
    if m:
        info["fps"] = float(m.group(1))
    info.setdefault("fps", 25.0)
    info.setdefault("duration", 0.0)
    info.setdefault("width", 0)
    info.setdefault("height", 0)
    return info


def iter_frames(ffmpeg, path, crop, fps):
    """Yield rgb24 frames of the crop region.

    ``crop`` is (x, y, w, h).  ``exact=1`` is mandatory: without it ffmpeg
    rounds the crop height down to the chroma grid (480x55 -> 480x54) and the
    byte stream no longer lines up with the frame size we read.
    """
    x, y, w, h = crop
    vf = "crop=%d:%d:%d:%d:exact=1,fps=%.6f,format=rgb24" % (w, h, x, y, fps)
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-i", path, "-vf", vf,
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    need = w * h * 3
    try:
        while True:
            buf = proc.stdout.read(need)
            if buf is None or len(buf) < need:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        proc.wait()


def grab_frame(ffmpeg, path, crop, t):
    """One frame at time ``t`` (used for the crops)."""
    x, y, w, h = crop
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-ss", "%.3f" % t, "-i", path,
           "-frames:v", "1", "-vf", "crop=%d:%d:%d:%d:exact=1" % (w, h, x, y),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    buf = proc.stdout.read(w * h * 3)
    proc.stdout.close()
    proc.wait()
    if len(buf) < w * h * 3:
        return None
    return np.frombuffer(buf, np.uint8).reshape(h, w, 3)


# --------------------------------------------------------------------------
# image helpers
# --------------------------------------------------------------------------
def white_mask(frame, bright, neutral):
    """Pixels that are bright and (almost) colourless -> candidate glyph ink."""
    mx = frame.max(axis=2).astype(np.int16)
    mn = frame.min(axis=2).astype(np.int16)
    return ((mn >= bright) & ((mx - mn) <= neutral)).astype(np.uint8)


def glyph_components(mask, min_h, max_h, min_w, max_w, min_area,
                     fill_lo, fill_hi):
    """Connected components that look like pieces of a glyph."""
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    boxes = []
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if not (min_h <= h <= max_h) or not (min_w <= w <= max_w):
            continue
        if area < min_area:
            continue
        fill = area / float(max(1, w * h))
        if fill < fill_lo or fill > fill_hi:
            continue
        boxes.append((int(x), int(y), int(w), int(h)))
    return boxes


def _rows(boxes, row_tol=0.35):
    """Split the components into text rows.

    Text on the same line shares a baseline, so rows are clustered by the
    bottom edge of the components.  A title line and the translation line
    under it have different baselines and must not end up in the same chain.
    """
    ordered = sorted(boxes, key=lambda b: b[1] + b[3])
    rows = []
    for b in ordered:
        bottom = b[1] + b[3]
        best, best_d = None, None
        for r in rows:
            d = abs(bottom - r["bottom"])
            if d <= max(3.0, row_tol * max(b[3], r["h"])) and (best_d is None or d < best_d):
                best, best_d = r, d
        if best is None:
            rows.append({"bottom": bottom, "h": b[3], "boxes": [b]})
        else:
            best["boxes"].append(b)
            best["bottom"] = max(best["bottom"], bottom)
            best["h"] = max(best["h"], b[3])
    return rows


def chain_groups(boxes, gap, min_comps=2, max_width_frac=0.85, band_w=0):
    """Group the components into horizontal text runs, one row at a time."""
    chains = []
    for row in _rows(boxes):
        ordered = sorted(row["boxes"], key=lambda b: b[0])
        cur = [ordered[0]]
        for box in ordered[1:]:
            prev_right = max(c[0] + c[2] for c in cur)
            if box[0] - prev_right <= gap:
                cur.append(box)
            else:
                chains.append(cur)
                cur = [box]
        chains.append(cur)
    keep = []
    for chain in chains:
        if len(chain) < min_comps:
            continue
        width = max(c[0] + c[2] for c in chain) - min(c[0] for c in chain)
        if band_w and width > band_w * max_width_frac:
            continue
        # a text line has glyphs of a similar height; anything much shorter or
        # taller is a piece of the background that happens to sit on the line
        heights = sorted(c[3] for c in chain)
        med = heights[len(heights) // 2]
        chain = [c for c in chain
                 if 0.55 * med <= c[3] <= 1.8 * med and c[2] <= 3.2 * c[3]]
        if len(chain) < min_comps:
            continue
        keep.append(chain)
    return keep


def band_support(ffmpeg, path, width, height, bright=235, neutral=26,
                 samples=24):
    """Row histogram of bright pixels -> guess where the subtitle lives."""
    rows = np.zeros(height, np.int64)
    dur = probe(ffmpeg, path)["duration"]
    times = np.linspace(0.0, max(0.0, dur - 0.2), samples)
    for t in times:
        frame = grab_frame(ffmpeg, path, (0, 0, width, height), float(t))
        if frame is None:
            continue
        rows += white_mask(frame, bright, neutral).sum(axis=1)
    return rows


def guess_band(rows, peak_frac=0.20, margin=10):
    """Turn the row histogram into a candidate band."""
    peak = rows.max()
    if peak <= 0:
        return 0, rows.shape[0]
    hot = rows >= peak * peak_frac
    spans, start = [], None
    for i, flag in enumerate(hot):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(hot)))
    spans = [s for s in spans if s[1] - s[0] >= 4]
    if not spans:
        return 0, rows.shape[0]
    best = max(spans, key=lambda s: (s[1] - s[0]) * int(rows[s[0]:s[1]].sum()))
    return max(0, best[0] - margin), min(rows.shape[0], best[1] + margin)


# --------------------------------------------------------------------------
# tracking
# --------------------------------------------------------------------------
def _center(c):
    return c[0] + c[2] / 2.0, c[1] + c[3] / 2.0


def _matched_count(src, dst, tol=4.0):
    """How many components of ``src`` have a near twin inside ``dst``."""
    taken = [False] * len(dst)
    hits = 0
    for a in src:
        ax, ay = _center(a)
        best, bestd = None, None
        for j, b in enumerate(dst):
            if taken[j]:
                continue
            bx, by = _center(b)
            d = abs(ax - bx) + abs(ay - by)
            if d <= tol and (bestd is None or d < bestd):
                best, bestd = j, d
        if best is not None:
            taken[best] = True
            hits += 1
    return hits


def chain_score(a, b, tol=4.0):
    """How similar two text runs are, 0..1.

    Two subtitles that sit in the same rows have very similar bounding boxes,
    so the box alone cannot tell them apart -- but their glyphs are in
    different places.  Compare the individual components instead.
    """
    if not a or not b:
        return 0.0
    both = _matched_count(a, b, tol) + _matched_count(b, a, tol)
    return both / float(len(a) + len(b))


def track_lines(chain_list, fps, match_th=0.70, gap=0.4):
    """Follow every text run through the frames.

    Returns a list of tracks: {"comps": [...], "frames": {frame_index: ...}}.
    """
    gap_frames = max(1, int(round(gap * fps)))
    active, done = [], []
    for t, chains in enumerate(chain_list):
        used = set()
        for tr in active:
            best_i, best_s = None, 0.0
            for ci, c in enumerate(chains):
                if ci in used:
                    continue
                s = chain_score(tr["comps"], c)
                if s > best_s:
                    best_i, best_s = ci, s
            if best_i is not None and best_s >= match_th:
                used.add(best_i)
                tr["comps"] = chains[best_i]
                tr["frames"].add(t)
                tr["last"] = t
        for ci, c in enumerate(chains):
            if ci not in used:
                active.append({"comps": c, "frames": {t}, "start": t, "last": t})
        keep = []
        for tr in active:
            if t - tr["last"] <= gap_frames:
                keep.append(tr)
            else:
                done.append(tr)
        active = keep
    done.extend(active)
    return done


def merge_similar_tracks(tracks, score_th=0.80, max_gap=3.0, fps=25.0):
    """Join tracks that show the same text but were broken apart.

    A bright background can hide the subtitle for a moment; the text comes
    back unchanged but the tracker starts a new track for it.  Those pieces
    are merged back together, otherwise every flicker becomes a subtitle
    boundary.
    """
    out = []
    for tr in sorted(tracks, key=lambda t: t["start"]):
        span = tr["last"] - tr["start"] + 1
        placed = False
        for o in out:
            gap = (tr["start"] - o["last"]) / float(fps)
            if gap < 0 or gap > max_gap:
                continue
            if chain_score(o["comps"], tr["comps"]) < score_th:
                continue
            o["frames"] = o["frames"] | tr["frames"]
            o["start"] = min(o["start"], tr["start"])
            o["last"] = max(o["last"], tr["last"])
            o["n_active"] += len(tr["frames"])
            o["n_span"] += span
            if len(tr["comps"]) > len(o["comps"]):
                o["comps"] = tr["comps"]
            placed = True
            break
        if not placed:
            out.append(dict(tr, frames=set(tr["frames"]),
                            n_active=len(tr["frames"]), n_span=span))
    return out


def segments_from_tracks(tracks, nframes, fps, min_line_dur=1.0, min_cov=0.60,
                         min_dur=1.0):
    """Turn the surviving text lines into subtitle spans."""
    edges = set()
    for tr in tracks:
        span = tr["last"] - tr["start"] + 1
        if span / fps < min_line_dur:
            continue
        if tr["n_active"] / float(tr["n_span"]) < min_cov:
            continue
        edges.add(tr["start"])
        edges.add(tr["last"] + 1)
    ordered = sorted(e for e in edges if e <= nframes)
    segs = []
    for i in range(len(ordered) - 1):
        a, b = ordered[i], ordered[i + 1]
        if (b - a) / fps >= min_dur:
            segs.append((a / fps, b / fps))
    return segs


def merge_spans(spans, overlap=0.60):
    """Merge the spans that describe the same subtitle."""
    spans = sorted(spans)
    merged = []
    for s in spans:
        if merged:
            lo = max(merged[-1][0], s[0])
            hi = min(merged[-1][1], s[1])
            inter = max(0.0, hi - lo)
            shorter = min(merged[-1][1] - merged[-1][0], s[1] - s[0])
            if shorter > 0 and inter / shorter >= overlap:
                merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]))
                continue
        merged.append((s[0], s[1]))
    return merged


# --------------------------------------------------------------------------
# crops
# --------------------------------------------------------------------------
def render_crop(frame, bright, mode, thresh):
    """Black background, keep the ink pixels of the original frame."""
    out = np.zeros_like(frame)
    if mode == "neutral":
        mx = frame.max(axis=2).astype(np.int16)
        mn = frame.min(axis=2).astype(np.int16)
        keep = (mn >= bright) & ((mx - mn) <= 26)
    else:
        keep = frame.max(axis=2) >= thresh
    out[keep] = frame[keep]
    return out


def export_crops(ffmpeg, path, crop, segs, out_dir, prefix, bright, mode,
                 thresh, pad=4):
    """One PNG per segment, grabbed at the middle of the segment."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for idx, (a, b) in enumerate(segs):
        frame = grab_frame(ffmpeg, path, crop, (a + b) / 2.0)
        if frame is None:
            continue
        img = render_crop(frame, bright, mode, thresh)
        if pad:
            img = cv2.copyMakeBorder(img, pad, pad, pad, pad,
                                     cv2.BORDER_CONSTANT, value=(0, 0, 0))
        name = "%s_%03d.png" % (prefix, idx + 1)
        cv2.imwrite(os.path.join(out_dir, name), img[:, :, ::-1])
        written.append(name)
    return written


# --------------------------------------------------------------------------
# evaluation helper
# --------------------------------------------------------------------------
def read_srt_times(path):
    txt = open(path, encoding="utf-8-sig").read()
    out = []
    for a, b, c, d, e, f, g, h in re.findall(
            r"(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)", txt):
        start = int(a) * 3600 + int(b) * 60 + int(c) + int(d) / 1000.0
        end = int(e) * 3600 + int(f) * 60 + int(g) + int(h) / 1000.0
        out.append((start, end))
    return out


def evaluate(segments, srt_path, tol=0.5):
    """Compare detected spans against a reference SRT (start times)."""
    truth = read_srt_times(srt_path)
    ref = [s for s, _ in truth[1:]]
    starts = [s for s, _ in segments]
    hit, used, errs = 0, set(), []
    for c in ref:
        cand = [(abs(t - c), k) for k, t in enumerate(starts) if k not in used]
        if cand:
            d, k = min(cand)
            if d <= tol:
                used.add(k)
                hit += 1
                errs.append(starts[k] - c)
    extra = [round(starts[k], 2) for k in range(len(starts)) if k not in used]
    miss = []
    for c in ref:
        if not any(abs(starts[k] - c) <= tol and k in used
                   for k in range(len(starts))):
            miss.append(round(c, 2))
    return hit, len(ref), errs, extra, miss


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default=None, help="output directory")
    ap.add_argument("--prefix", default="sub")
    ap.add_argument("--band", default=None, help="y0,y1 in source pixels")
    ap.add_argument("--fps", type=float, default=10.0, help="sampling fps")
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--bright", type=int, default=235)
    ap.add_argument("--neutral", type=int, default=26)
    ap.add_argument("--min-h", type=int, default=6)
    ap.add_argument("--max-h", type=int, default=70)
    ap.add_argument("--max-h-mul", type=float, default=2.2,
                    help="also drop components taller than this * median height")
    ap.add_argument("--min-w", type=int, default=1)
    ap.add_argument("--max-w", type=int, default=140)
    ap.add_argument("--min-area", type=int, default=10)
    ap.add_argument("--fill-lo", type=float, default=0.06)
    ap.add_argument("--fill-hi", type=float, default=0.97)
    ap.add_argument("--gap-mul", type=float, default=0.8)
    ap.add_argument("--min-comps", type=int, default=2)
    ap.add_argument("--max-chain-frac", type=float, default=0.85)
    ap.add_argument("--ctr-lo", type=float, default=0.10)
    ap.add_argument("--ctr-hi", type=float, default=0.90)
    ap.add_argument("--match-th", type=float, default=0.55)
    ap.add_argument("--merge-score", type=float, default=0.80)
    ap.add_argument("--merge-gap", type=float, default=3.0)
    ap.add_argument("--gap", type=float, default=0.4, help="track gap seconds")
    ap.add_argument("--min-line-dur", type=float, default=1.0)
    ap.add_argument("--min-cov", type=float, default=0.60)
    ap.add_argument("--min-dur", type=float, default=1.0)
    ap.add_argument("--merge-overlap", type=float, default=0.60)
    ap.add_argument("--cuts", default=None, help="manual spans 'a-b,a-b,...'")
    ap.add_argument("--render-mode", choices=("neutral", "bright"), default="neutral")
    ap.add_argument("--render-thresh", type=int, default=110)
    ap.add_argument("--eval-srt", default=None)
    ap.add_argument("--no-crops", action="store_true")
    ap.add_argument("--dump-chains", default=None)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    ffmpeg = find_ffmpeg(args.ffmpeg)
    info = probe(ffmpeg, args.video)
    if not info["width"]:
        raise SystemExit("could not probe %s" % args.video)
    W, H = info["width"], info["height"]
    if args.verbose:
        print("[probe] %dx%d fps=%.3f dur=%.2fs"
              % (W, H, info["fps"], info["duration"]), file=sys.stderr)

    if args.band:
        y0, y1 = (int(v) for v in args.band.split(","))
    else:
        rows = band_support(ffmpeg, args.video, W, H, args.bright, args.neutral)
        y0, y1 = guess_band(rows)
        if args.verbose:
            print("[band] %d..%d" % (y0, y1), file=sys.stderr)
    y0 = max(0, y0)
    y1 = min(H, y1)
    if y1 - y0 < 8:
        raise SystemExit("band %d..%d is too small" % (y0, y1))

    crop = (0, y0, W, y1 - y0)

    chain_list = []
    for frame in iter_frames(ffmpeg, args.video, crop, args.fps):
        wm = white_mask(frame, args.bright, args.neutral)
        boxes = glyph_components(wm, args.min_h, args.max_h, args.min_w,
                                 args.max_w, args.min_area, args.fill_lo,
                                 args.fill_hi)
        heights = sorted(b[3] for b in boxes)
        med_h = heights[len(heights) // 2] if heights else 10
        max_h = min(args.max_h, int(round(args.max_h_mul * med_h)))
        boxes = [b for b in boxes if b[3] <= max_h]
        gap = max(2.0, args.gap_mul * med_h)
        chains = []
        for g in chain_groups(boxes, gap, args.min_comps,
                              args.max_chain_frac, W):
            x0 = min(b[0] for b in g)
            x1 = max(b[0] + b[2] for b in g)
            cx = (x0 + x1) / 2.0
            if W * args.ctr_lo <= cx <= W * args.ctr_hi:
                chains.append(sorted(g))
        chain_list.append(chains)
    if not chain_list:
        raise SystemExit("no frames decoded")

    if args.cuts:
        segs = []
        for part in args.cuts.split(","):
            a, b = part.split("-")
            segs.append((float(a), float(b)))
    else:
        tracks = track_lines(chain_list, args.fps, args.match_th, args.gap)
        tracks = merge_similar_tracks(tracks, args.merge_score, args.merge_gap,
                                      args.fps)
        segs = segments_from_tracks(tracks, len(chain_list), args.fps,
                                    args.min_line_dur, args.min_cov, args.min_dur)
        segs = merge_spans(segs, args.merge_overlap)
    if args.verbose:
        print("[segments] %d" % len(segs), file=sys.stderr)

    if args.dump_chains:
        with open(args.dump_chains, "w", encoding="utf-8") as fh:
            for i, chains in enumerate(chain_list):
                fh.write("%.3f\t%s\n" % (i / args.fps, " | ".join(
                    " ".join("%d,%d,%d,%d" % c for c in chain)
                    for chain in chains)))

    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.video)),
                                       "_detect")
    os.makedirs(out_dir, exist_ok=True)
    records = []
    for idx, (a, b) in enumerate(segs):
        records.append({"name": "%s_%03d" % (args.prefix, idx + 1),
                        "start": round(a, 3), "end": round(b, 3),
                        "duration": round(b - a, 3),
                        "band": [y0, y1]})
    if not args.no_crops:
        names = export_crops(ffmpeg, args.video, crop, segs,
                             os.path.join(out_dir, "crops"), args.prefix,
                             args.bright, args.render_mode, args.render_thresh)
        for rec, name in zip(records, names):
            rec["crop"] = os.path.join(out_dir, "crops", name)

    payload = {"video": os.path.abspath(args.video),
               "width": W, "height": H, "fps": args.fps,
               "duration": round(info["duration"], 3),
               "band": [y0, y1],
               "segments": records}
    with open(os.path.join(out_dir, "segments.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.eval_srt:
        hit, total, errs, extra, miss = evaluate(segs, args.eval_srt)
        print("[eval] hits %d/%d  err=[%s]" % (hit, total,
              " ".join("%+.2f" % e for e in errs)))
        print("[eval] extra=%s" % (extra,))
        print("[eval] missing=%s" % (miss,))


if __name__ == "__main__":
    main()
