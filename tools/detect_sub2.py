#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Detect the burned-in Japanese subtitles of the VOICEROID music-theory video.

Measured facts about this video (1920x1080, 16 fps, 23:58):

* Every subtitle / character line / annotation is drawn as **white glyph
  fill + a coloured outline**.  The outline forms a closed shell around the
  glyphs, the white fill lives *inside* that shell - so the fill and the
  outline are two different connected components.
* Solid (outline-less) text - the big title "コード進行作成テクニック３選", the
  chord diagrams "CM7 … C,E,G,B", the lane labels "FM7 G CM7" - has no
  coloured shell around it and is therefore not a subtitle.
* The shell of one text line often breaks into several pieces, so the pieces
  have to be merged back into a line, and the lines into a paragraph.

The detector therefore looks for a **coloured shell that encloses white
pixels** and uses that as the text region:

    coloured component  ->  holes (enclosed background)  ->  white fill inside

Components are computed **per hue bucket**, so a pink speech bubble and the
orange outline of the text inside it stay separate.

Text is then tracked frame by frame: a long narration line and a short
character line that are on screen at the same time become two separate cues
instead of one duplicated blob.

Usage:
    python detect_sub2.py --video <mp4> --out <dir> --prefix s1 \
        --fps 4 --crop-dir <dir>
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

# --- colour constants (OpenCV HSV: H 0..179, S 0..255, V 0..255) ---
WHITE_S = 45          # saturation at or below -> neutral (white / grey)
WHITE_V = 160         # value at or above -> bright enough to be a white fill
SAT_S = 55            # saturation at or above -> coloured
SAT_V = 90            # value at or above for a coloured pixel

# The outline colours this video uses, measured pixel by pixel:
#   orange dialogue   H  8..22  S 210..240  V 215..240
#   yellow narration  H 30..40  S 205..240  V 200..240
#   lavender notes    H 115..135 S 65..105  V 120..205
#   pink bubble text  H 160..180 S 95..155  V 160..220
# The olive coloured piano-roll strip behind the third narration line has the
# *same hue* as the yellow outline (H ~29) but a saturation of only ~38, so the
# outlines have to be separated by saturation, not by hue.
#   name, hue_lo, hue_hi, sat_min, val_min
FAMILIES = (
    ("warm", 5, 45, 150, 170),     # orange + yellow
    ("lav", 105, 145, 55, 110),    # lavender
    ("pink", 150, 180, 90, 150),   # pink
)

# a text shell
MIN_SHELL_AREA = 120
MIN_SHELL_H = 42      # subtitles are ~70 px tall, chord labels ~25 px
MAX_SHELL_H = 115
MIN_SHELL_W = 30
MAX_SHELL_BOX = 400000      # bigger than this -> background panel
MIN_FILL_PX = 250
MIN_FILL_RATIO = 0.20       # white fill / shell area
FILL_CLOSE = 41             # morphological closing used to recover the fill
MIN_GLYPH_FILL = 60         # smallest white blob that may count as a glyph
INK_PAD = 26                # how far from the outline a bright pixel still counts
INK_STEPS = 3               # how many times the bright-pixel search is repeated

# static UI (the fixed side panel, the scroll arrows) shows up in nearly every
# frame and has to be dropped
UI_SAMPLES = 80
UI_RATIO = 0.5
UI_IOU = 0.6
UI_BLOCK_IOU = 0.35

# grouping
ROW_OVERLAP = 0.6          # vertical overlap that makes two shells one row
ROW_GAP_X = 90             # horizontal gap that still makes one text run
BLOCK_GAP_Y = 40           # vertical gap that still makes one paragraph
BLOCK_CX = 160
BLOCK_OVERLAP = 0.20
MIN_BLOCK_W = 120          # a subtitle line is never this narrow
MIN_BLOCK_ASPECT = 1.2     # width / height - UI blobs are taller than wide

# tracking
IOU_SAME = 0.80
MOVE_X = 18
MOVE_Y = 14
TRACK_GAP = 0.6             # a track survives this many missing seconds

INK_W, INK_H = 40, 20


def hue_layers(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    white = ((s <= WHITE_S) & (v >= WHITE_V)).astype(np.uint8)
    return h, s, v, white


def hole_mask(comp):
    """Background pixels enclosed by the component (its holes)."""
    c = cv2.copyMakeBorder(comp, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    inv = (1 - c).astype(np.uint8)
    ff = np.zeros((inv.shape[0] + 2, inv.shape[1] + 2), np.uint8)
    cv2.floodFill(inv, ff, (0, 0), 2)
    return (inv == 1).astype(np.uint8)[1:-1, 1:-1]


def fill_of(comp, white):
    """Recover the white glyph fill that belongs to a coloured outline.

    The outline is drawn as a ring around every glyph and a black inner
    shadow sits between outline and fill, so the fill is *not* a hole of the
    outline component.  Three sources are combined:

    * a morphological closing of the outline reproduces the filled shape of the
      glyphs and therefore finds the fill even where the outline contour has a
      gap,
    * a perfectly closed outline is handled by the plain hole test,
    * a plain dilation of the outline catches the glyphs whose outline is
      broken into pieces - the lavender halo of the short character lines
      fragments so badly that neither the closing nor the hole test reaches
      the white fill, and the first characters of such a line were lost.
    """
    h = comp.shape[0]
    k = max(9, min(FILL_CLOSE, int(0.45 * h)))
    closed = cv2.morphologyEx(comp, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    wf = (white & closed).astype(np.uint8)
    # a perfectly closed outline is handled by the plain hole test as well
    wf |= (white & hole_mask(comp)).astype(np.uint8)
    # a fragmented outline (thin lavender halo) still surrounds its fill
    pad = max(12, min(FILL_CLOSE, int(0.55 * h)))
    near_fill = cv2.dilate(comp, np.ones((pad, pad), np.uint8))
    wf |= (white & near_fill).astype(np.uint8)
    return wf


def text_like(wf, shell_h):
    """The white fill must look like a row of glyphs, not a picture.

    Character illustrations and UI panels also carry a pale coloured fill
    inside a saturated shell, but that fill forms one big blob or a long
    streak - a text line produces several small blocks of similar height.
    """
    n, lab, stats, _ = cv2.connectedComponentsWithStats(wf, 8)
    good = 0
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if a < MIN_GLYPH_FILL:
            continue
        if h < 0.25 * shell_h or h > 0.98 * shell_h:
            continue
        if w > 3.0 * h:
            continue
        good += 1
    return good >= 2


def shells(frame):
    """Coloured components that enclose a white fill -> stroked text lines.

    The outline colour is not enough to recognise a subtitle: the olive piano
    roll strip behind the narration has the same hue as the yellow outline.
    Every family therefore carries its own saturation / value window, measured
    from the actual pixels of this video.
    """
    h, s, v, white = hue_layers(frame)
    found = []
    for name, hlo, hhi, smin, vmin in FAMILIES:
        bm = ((h >= hlo) & (h < hhi) & (s >= smin) & (v >= vmin)).astype(np.uint8)
        if int(bm.sum()) < 400:
            continue
        n, lab, stats, _ = cv2.connectedComponentsWithStats(bm, 8)
        for i in range(1, n):
            x, y, w, hh, a = stats[i]
            if a < MIN_SHELL_AREA or w * hh > MAX_SHELL_BOX:
                continue
            if hh < MIN_SHELL_H or hh > MAX_SHELL_H or w < MIN_SHELL_W:
                continue
            comp = (lab[y:y + hh, x:x + w] == i).astype(np.uint8)
            wf = fill_of(comp, white[y:y + hh, x:x + w])
            nf = int(wf.sum())
            if nf < MIN_FILL_PX or nf < MIN_FILL_RATIO * a:
                continue
            if not text_like(wf, hh):
                continue
            # The fill is separated from the outline by a black inner shadow, so
            # the hole test does not always reach it (a row of glyphs whose
            # outlines merged into one blob has no closed hole at all).  Any
            # bright pixel close to the outline belongs to the glyph; the
            # search is repeated so that strokes further inside (the inner
            # strokes of a dense kanji) are picked up as well.
            near = comp
            for _ in range(INK_STEPS):
                near = cv2.dilate(near, np.ones((INK_PAD, INK_PAD), np.uint8))
                near = (near & (v[y:y + hh, x:x + w] >= 140)).astype(np.uint8)
            ink = comp | wf | near
            ys = np.where(ink.any(axis=1))[0]
            xs = np.where(ink.any(axis=0))[0]
            if not len(xs) or not len(ys):
                continue
            found.append({
                "x0": int(x + xs[0]), "y0": int(y + ys[0]),
                "x1": int(x + xs[-1] + 1), "y1": int(y + ys[-1] + 1),
                "area": int(a), "fill": int(nf), "ink": ink, "fam": name,
            })
    return found


def _pack(items, x0, y0, x1, y1):
    """union of the ink of several items into one box"""
    canvas = np.zeros((y1 - y0, x1 - x0), np.uint8)
    for it in items:
        yy = it["y0"] - y0
        xx = it["x0"] - x0
        hgt, wid = it["ink"].shape
        canvas[yy:yy + hgt, xx:xx + wid] |= it["ink"]
    return canvas


def _row(items):
    items = sorted(items, key=lambda s: s["x0"])
    return {"y0": min(s["y0"] for s in items), "y1": max(s["y1"] for s in items),
            "x0": min(s["x0"] for s in items), "x1": max(s["x1"] for s in items),
            "items": items}


def merge_rows(items):
    """shells -> text rows (one horizontal line of text).

    First the shells are collected into horizontal bands (shells that overlap
    vertically), then every band is cut into runs of neighbouring shells.

    The cut has to be done band by band and left to right.  A greedy
    first-fit over the raw list would put a wide shell on the right into its
    own row before the shells in the middle have been joined, and the line
    would end up in two overlapping blocks.
    """
    items = sorted(items, key=lambda s: (s["y0"], s["x0"]))
    bands = []
    for s in items:
        placed = False
        for b in bands:
            h = min(s["y1"], b["y1"]) - max(s["y0"], b["y0"])
            small = min(s["y1"] - s["y0"], b["y1"] - b["y0"])
            if small > 0 and h >= ROW_OVERLAP * small:
                b["y0"] = min(b["y0"], s["y0"])
                b["y1"] = max(b["y1"], s["y1"])
                b["items"].append(s)
                placed = True
                break
        if not placed:
            bands.append({"y0": s["y0"], "y1": s["y1"], "items": [s]})
    rows = []
    for b in bands:
        run = []
        for s in sorted(b["items"], key=lambda s: s["x0"]):
            if run and s["x0"] - run[-1]["x1"] > ROW_GAP_X:
                rows.append(_row(run))
                run = []
            run.append(s)
        if run:
            rows.append(_row(run))
    return rows


def group_blocks(rows):
    """text rows -> blocks (one on-screen utterance)."""
    rows = sorted(rows, key=lambda r: (r["y0"], r["x0"]))
    blocks = []
    for r in rows:
        cx = (r["x0"] + r["x1"]) / 2.0
        best, bi = None, None
        for k in range(len(blocks) - 1, -1, -1):
            b = blocks[k]
            gap = r["y0"] - b["y1"]
            if gap > BLOCK_GAP_Y:
                continue
            bcx = (b["x0"] + b["x1"]) / 2.0
            ov = min(r["x1"], b["x1"]) - max(r["x0"], b["x0"])
            narrow = min(r["x1"] - r["x0"], b["x1"] - b["x0"])
            ok_x = (narrow > 0 and ov >= BLOCK_OVERLAP * narrow) or abs(cx - bcx) <= BLOCK_CX
            if not ok_x:
                continue
            if best is None or gap < best:
                best, bi = gap, k
        if bi is None:
            blocks.append({"x0": r["x0"], "x1": r["x1"], "y0": r["y0"], "y1": r["y1"],
                           "rows": [r]})
        else:
            b = blocks[bi]
            b["x0"] = min(b["x0"], r["x0"])
            b["x1"] = max(b["x1"], r["x1"])
            b["y0"] = min(b["y0"], r["y0"])
            b["y1"] = max(b["y1"], r["y1"])
            b["rows"].append(r)
    for b in blocks:
        items = [s for r in b["rows"] for s in r["items"]]
        b["ink"] = _pack(items, b["x0"], b["y0"], b["x1"], b["y1"])
    # a text line is wide; the tall narrow blobs are the player UI
    # (scroll arrows, page counter) and parts of the character art
    keep = []
    for b in blocks:
        w = b["x1"] - b["x0"]
        h = b["y1"] - b["y0"]
        if w < MIN_BLOCK_W or w < MIN_BLOCK_ASPECT * h:
            continue
        keep.append(b)
    return keep


def ink_bits(block):
    """A small signature of the text block, used to recognise the same subtitle
    in the next frame.

    The resize has to run on float: with uint8 the INTER_AREA average of a thin
    text stroke is rounded down to 0, the signature became an all-zero matrix
    and every frame looked different from the previous one.
    """
    small = cv2.resize(block["ink"].astype(np.float32), (INK_W, INK_H),
                       interpolation=cv2.INTER_AREA)
    return (small > 0).astype(np.uint8)


def iou(a, b):
    inter = int(np.count_nonzero(a & b))
    union = int(np.count_nonzero(a | b))
    return inter / float(union) if union else 0.0


def same_block(a, b):
    """Is block b the same on-screen text as the track a?"""
    ax0, ay0, ax1, ay1 = a["box"]
    if (abs(ax0 - b["x0"]) > MOVE_X or abs(ay0 - b["y0"]) > MOVE_Y
            or abs(ax1 - b["x1"]) > MOVE_X or abs(ay1 - b["y1"]) > MOVE_Y):
        return False
    return iou(a["bits"], b["bits"]) >= IOU_SAME


def sample_frames(video, fps):
    """Yield (t, frame) at the requested sampling rate."""
    cap = cv2.VideoCapture(video)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 16.0
    step = max(1, int(round(src_fps / fps)))
    idx = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step:
            idx += 1
            continue
        ok, frame = cap.retrieve()
        idx += 1
        if ok and frame is not None and frame.size:
            yield idx / float(src_fps), frame
    cap.release()


def spread_frames(video, count):
    """count frames spread evenly over the whole video."""
    cap = cv2.VideoCapture(video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        cap.release()
        return []
    want = sorted(set(int(round((i + 0.5) * total / float(count)))
                     for i in range(count)))
    out = []
    idx = 0
    ki = 0
    while ki < len(want) and idx <= want[-1]:
        ok = cap.grab()
        if not ok:
            break
        idx += 1
        if idx != want[ki]:
            continue
        ok, frame = cap.retrieve()
        ki += 1
        if ok and frame is not None and frame.size:
            out.append(frame)
    cap.release()
    return out


def box_iou(a, b):
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / float(ua) if ua > 0 else 0.0


def static_ui_boxes(video, count=UI_SAMPLES, ratio=UI_RATIO):
    """Boxes that show up in nearly every frame -> fixed UI, not subtitles."""
    frames = spread_frames(video, count)
    if not frames:
        return []
    per_frame = []
    for f in frames:
        blocks = group_blocks(merge_rows(shells(f)))
        per_frame.append([(b["x0"], b["y0"], b["x1"], b["y1"]) for b in blocks])
    ui = []
    seen = set()
    for fb in per_frame:
        for bx in fb:
            key = tuple(v // 8 for v in bx)
            if key in seen:
                continue
            seen.add(key)
            hits = 0
            for fl in per_frame:
                if any(box_iou(bx, ob) >= UI_IOU for ob in fl):
                    hits += 1
            if hits >= ratio * len(per_frame):
                ui.append(bx)
    return ui


def detect(video, fps, ui_boxes=None):
    """-> list of tracks; each track is one on-screen utterance."""
    tracks = []
    active = []
    ui_boxes = ui_boxes or []
    for t, frame in sample_frames(video, fps):
        blocks = group_blocks(merge_rows(shells(frame)))
        if ui_boxes:
            blocks = [b for b in blocks
                      if not any(box_iou((b["x0"], b["y0"], b["x1"], b["y1"]), u)
                                 >= UI_BLOCK_IOU for u in ui_boxes)]
        for b in blocks:
            b["bits"] = ink_bits(b)
        used = set()
        for tr in active:
            best, bi = 0.0, None
            for i, b in enumerate(blocks):
                if i in used:
                    continue
                sc = iou(tr["bits"], b["bits"])
                if sc > best and same_block(tr, b):
                    best, bi = sc, i
            if bi is not None:
                used.add(bi)
                tr["end"] = t
                tr["bits"] = blocks[bi]["bits"]
                tr["box"] = [blocks[bi]["x0"], blocks[bi]["y0"],
                             blocks[bi]["x1"], blocks[bi]["y1"]]
                tr["miss"] = 0.0
                tr["frames"] += 1
        keep = []
        for tr in active:
            if tr["miss"] > 0:
                # the track was already missing before this frame
                tr["miss"] += 1.0 / fps
                if tr["miss"] > TRACK_GAP:
                    tracks.append(tr)
                    continue
            else:
                # this is the first frame the track is not seen in
                tr["miss"] = 1.0 / fps
            keep.append(tr)
        active = keep
        for i, b in enumerate(blocks):
            if i in used:
                continue
            # A new track has to join "active", otherwise it is never matched
            # again and stays a zero-length stub that the min-duration filter
            # throws away.
            active.append({"start": t, "end": t, "bits": b["bits"],
                           "box": [b["x0"], b["y0"], b["x1"], b["y1"]],
                           "miss": 0.0, "frames": 1})
    tracks.extend(active)
    return tracks


def render_crops(video, tracks, out_dir, src_fps, ui_boxes=None):
    os.makedirs(out_dir, exist_ok=True)
    ui_boxes = ui_boxes or []
    want = {}
    for tr in tracks:
        want.setdefault(int(round(((tr["start"] + tr["end"]) / 2.0) * src_fps)), []).append(tr)
    keys = sorted(want)
    if not keys:
        return
    cap = cv2.VideoCapture(video)
    ki = 0
    idx = 0
    while ki < len(keys) and idx <= keys[-1]:
        ok = cap.grab()
        if not ok:
            break
        idx += 1
        if idx != keys[ki]:
            continue
        ok, frame = cap.retrieve()
        ki += 1
        if not ok or frame is None or not frame.size:
            continue
        blocks = group_blocks(merge_rows(shells(frame)))
        if ui_boxes:
            blocks = [b for b in blocks
                      if not any(box_iou((b["x0"], b["y0"], b["x1"], b["y1"]), u)
                                 >= UI_BLOCK_IOU for u in ui_boxes)]
        for tr in want[keys[ki - 1]]:
            X0, Y0, X1, Y1 = tr["box"]
            pad = 10
            X0, Y0 = max(0, X0 - pad), max(0, Y0 - pad)
            X1, Y1 = min(frame.shape[1], X1 + pad), min(frame.shape[0], Y1 + pad)
            canvas = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
            for b in blocks:
                if b["x0"] >= X0 and b["x1"] <= X1 and b["y0"] >= Y0 and b["y1"] <= Y1:
                    canvas[b["y0"] - Y0:b["y1"] - Y0, b["x0"] - X0:b["x1"] - X0] |= b["ink"]
            src = frame[Y0:Y1, X0:X1]
            mask = canvas > 0
            out = np.zeros_like(src)
            out[mask] = src[mask]
            if out.shape[1] > 1500:
                sc = 1500.0 / out.shape[1]
                out = cv2.resize(out, (1500, max(1, int(out.shape[0] * sc))),
                                 interpolation=cv2.INTER_AREA)
            path = os.path.join(out_dir, "%s.png" % tr["name"])
            cv2.imwrite(path, out)
            tr["crop"] = path
            tr["crop_box"] = [X0, Y0, X1, Y1]
    cap.release()


def main(argv=None):
    ap = argparse.ArgumentParser(description="detect stroked subtitles")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prefix", default="s1")
    ap.add_argument("--fps", type=float, default=4.0)
    ap.add_argument("--min-dur", type=float, default=0.5)
    ap.add_argument("--crop-dir", default="")
    args = ap.parse_args(argv)

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit("cannot open video")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 16.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    print("video %dx%d %.2ffps %d frames (%.1fs)" % (W, H, src_fps, total,
                                                     total / float(src_fps)))

    print("tracking the text ...")
    ui = static_ui_boxes(args.video)
    print("static UI boxes: %d" % len(ui))
    tracks = detect(args.video, args.fps, ui)
    tracks = [t for t in tracks if t["end"] - t["start"] >= args.min_dur]
    tracks.sort(key=lambda t: (t["start"], t["box"][1], t["box"][0]))
    for i, t in enumerate(tracks, 1):
        t["name"] = "%s_%03d" % (args.prefix, i)
    print("tracks: %d" % len(tracks))

    os.makedirs(args.out, exist_ok=True)
    meta = {"video": args.video, "width": W, "height": H, "fps": src_fps,
            "duration": round(total / float(src_fps), 3),
            "mode": "stroked-shell", "segments": []}
    for t in tracks:
        meta["segments"].append({
            "name": t["name"],
            "start": round(t["start"], 3),
            "end": round(t["end"], 3),
            "duration": round(t["end"] - t["start"], 3),
            "box": t["box"],
        })
    path = os.path.join(args.out, "segments.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("wrote %s" % path)

    if args.crop_dir:
        print("rendering crops ...")
        render_crops(args.video, tracks, args.crop_dir, src_fps, ui)
        for seg in meta["segments"]:
            for t in tracks:
                if t["name"] == seg["name"]:
                    seg["crop"] = t.get("crop")
                    seg["crop_box"] = t.get("crop_box")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        print("crops written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
