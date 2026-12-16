"""Face-tracked framing for vertical clips.

Output: list of static framing segments (seconds, relative to clip start):
  {"start", "end", "mode": "face" | "split" | "wide", "x": center 0..1, "x2": second face (split), "faces": [x...]}
"faces" lists every face center seen in the segment, so the editor can offer them as choices.
"""
import hashlib
import subprocess
import urllib.request
from fractions import Fraction

import numpy as np

MODEL_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
MODEL_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
FPS, W = 6, 640           # face analysis rate and width (cuts are checked on every frame)
MIN_HOLD = 0.8            # seconds a new speaker must lead before the framing switches (quick back-and-forth cuts)
BOTH_RATIO, BOTH_MIN = 0.85, 12.0  # both talking: 2nd person's mouth motion >= 85% of the 1st and above 12
                          # (typical talking motion ~20, still faces ~6, measured on a podcast)
CUT_THRESHOLD = 0.5       # histogram correlation below this = camera cut
MIN_SEG = 1.0             # shorter framing segments are merged into a neighbour (avoids flicker at cuts)


def model_path():
    from .pipeline import ROOT  # late import: pipeline imports this module
    p = ROOT / "models" / "yunet.onnx"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        data = urllib.request.urlopen(MODEL_URL, timeout=60).read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA:
            raise RuntimeError("Face model download is corrupted (checksum mismatch)")
        p.write_bytes(data)
    return p


def frames(src, start, dur, src_w, src_h, fps):
    """Yields (frame index, bgr frame) for every frame at the constant rate fps, scaled to width W."""
    h = round(src_h * W / src_w / 2) * 2
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", str(src),
                          "-t", f"{dur:.3f}", "-vf", f"fps={fps},scale={W}:{h}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE)
    size, i = W * h * 3, 0
    while (buf := p.stdout.read(size)) and len(buf) == size:
        yield i, np.frombuffer(buf, np.uint8).reshape(h, W, 3)
        i += 1
    p.stdout.close()
    p.wait()


def analyze(src, start, dur, src_w, src_h, on_frac=None, fps=30.0):
    """Per sampled frame (~FPS a second, plus the first frame after each camera cut):
    (t, is_cut, [(x_center 0..1, face_width 0..1, mouth_motion)]). Cut times are exact to the frame."""
    import cv2
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)  # YuNet prints a harmless backend warning
    det = None
    prev_hist, sample_hist, prev_mouths, out = None, None, {}, []
    rate = float(Fraction(str(fps)))  # fps may be ffprobe's exact "30000/1001"
    step = max(1, round(rate / FPS))
    total = max(1, int(dur * rate))
    for i, f in frames(src, start, dur, src_w, src_h, fps):
        t = i / rate
        if det is None:
            det = cv2.FaceDetectorYN.create(str(model_path()), "", (f.shape[1], f.shape[0]), 0.7)
        hist = cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        differs = lambda h: h is not None and cv2.compareHist(h, hist, cv2.HISTCMP_CORREL) < CUT_THRESHOLD
        # frame-to-frame finds hard cuts exactly; vs. the last sample catches slow dissolves
        cut = differs(prev_hist) or (i % step == 0 and differs(sample_hist))
        prev_hist = hist
        if not cut and i % step:
            continue
        sample_hist = hist
        if cut:
            prev_mouths = {}
        faces = det.detect(f)[1]
        gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        found, mouths = [], {}
        for face in (faces if faces is not None else []):
            x, y, w, h = face[:4]
            mlx, mly, mrx, mry = face[10:14]  # mouth corner landmarks
            cy = (mly + mry) / 2
            x0, x1 = int(max(0, mlx - w * .1)), int(min(f.shape[1], mrx + w * .1))
            y0, y1 = int(max(0, cy - h * .15)), int(min(f.shape[0], cy + h * .2))
            if x1 - x0 < 4 or y1 - y0 < 4:
                continue
            patch = cv2.resize(gray[y0:y1, x0:x1], (32, 16)).astype(np.float32)
            xc = (x + w / 2) / f.shape[1]
            key = round(xc * 10)  # same face = same tenth of the frame width between samples
            near = [prev_mouths[k] for k in (key - 1, key, key + 1) if k in prev_mouths]
            motion = float(np.mean(np.abs(patch - near[0]))) if near else 0.0
            mouths[key] = patch
            found.append((float(xc), float(w / f.shape[1]), motion))
        prev_mouths = mouths
        out.append((t, cut, found))
        if on_frac and i % 30 == 0:
            on_frac(min(1.0, i / total))
    return out


def framing(samples, dur):
    """Turns per-frame analysis into static framing segments."""
    # 1. split at camera cuts
    shots, cur = [], []
    for s in samples:
        if s[1] and cur:
            shots.append(cur)
            cur = []
        cur.append(s)
    if cur:
        shots.append(cur)

    segs = []
    for n, shot in enumerate(shots):
        first = len(segs)
        _shot_segs(shot, segs)
        if n:
            segs[first]["cut"] = True  # starts at a camera cut

    # 4. close segments; merge same-framing neighbours and absorb flicker (< MIN_SEG) into the previous one.
    # A short leftover shot at the clip's very start or end (frames of the previous/next camera angle) is
    # absorbed too, and marked: the render freezes the real shot's first/last frame over it.
    for i, s in enumerate(segs):
        s["end"] = segs[i + 1]["start"] if i + 1 < len(segs) else dur
    out = []
    for i, s in enumerate(segs):
        short = s["end"] - s["start"] < MIN_SEG
        if out and (_same(out[-1], s) or short):
            if short and s.get("cut") and i == len(segs) - 1 and not _same(out[-1], s):
                out[-1]["hold_tail"] = round(s["end"] - s["start"], 2)
            out[-1]["end"] = s["end"]
        elif out and out[-1]["end"] - out[-1]["start"] < MIN_SEG:  # short first segment: take the next framing
            head = out[-1]["end"] - out[-1]["start"]
            out[-1] = {**s, "start": out[-1]["start"]}
            if s.get("cut") and len(out) == 1:
                out[-1]["hold_head"] = round(head, 2)
        else:
            out.append(s)
    for s in out:
        s.pop("cut", None)
        s["start"], s["end"] = round(s["start"], 2), round(s["end"], 2)
    return out or [{"start": 0, "end": round(dur, 2), "mode": "wide", "faces": []}]


def _shot_segs(shot, segs):
    """Framing segments for one camera shot: one face, both faces (split) or wide."""
    all_x = [x for _, _, fs in shot for x, _, _ in fs]
    people = _cluster(all_x)
    t0 = shot[0][0]
    if not people:
        segs.append({"start": t0, "mode": "wide", "faces": []})
        return
    if len(people) == 1:
        segs.append({"start": t0, "mode": "face", "x": people[0], "faces": people})
        return
    # who talks, per sample (mouth motion smoothed over ~1 s)
    talk = np.zeros((len(shot), len(people)))
    for i, (_, _, fs) in enumerate(shot):
        for x, _, m in fs:
            j = int(np.argmin([abs(x - p) for p in people]))
            talk[i, j] = max(talk[i, j], m)
    k = np.ones(FPS) / FPS
    talk = np.stack([np.convolve(talk[:, j], k, mode="same") for j in range(len(people))], 1)

    def want(i):  # person index, -1 for both (split), None for no clear signal
        o = np.argsort(talk[i])[::-1]
        a, b = talk[i, o[0]], talk[i, o[1]]
        if b >= BOTH_MIN and b >= BOTH_RATIO * a:
            return -1
        return int(o[0]) if a > 1.25 * b + 0.5 else None

    # start on whoever talks most in this shot; switch only after MIN_HOLD seconds of a new want
    active, since, start = int(np.argmax(talk.sum(0))), None, t0
    for i, (t, _, _) in enumerate(shot):
        w = want(i)
        if w is not None and w != active:
            since = since if since is not None else t
            if t - since >= MIN_HOLD:
                segs.append(_seg(start, active, people))
                active, start, since = w, since, None
        else:
            since = None
    segs.append(_seg(start, active, people))


def _seg(start, active, people):
    if active < 0:  # both talking at once: show the two main people
        return {"start": start, "mode": "split", "x": people[0], "x2": people[1], "faces": people}
    return {"start": start, "mode": "face", "x": people[active], "faces": people}


def _same(a, b):
    # exact match only: at a camera cut a small position change is invisible, and similar x can be a different person
    return a["mode"] == b["mode"] and a.get("x") == b.get("x") and a.get("x2") == b.get("x2")


def _cluster(xs, gap=0.12, min_share=0.15):
    """Groups face x-centers into people (sorted left→right); drops faces seen in < min_share of hits."""
    if not xs:
        return []
    xs = sorted(xs)
    groups = [[xs[0]]]
    for x in xs[1:]:
        if x - groups[-1][-1] < gap:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [round(float(np.median(g)), 3) for g in groups if len(g) >= min_share * len(xs)]


def track(src, clip, src_w, src_h, on_frac=None, fps=30.0):
    dur = clip["end"] - clip["start"]
    return framing(analyze(src, clip["start"], dur, src_w, src_h, on_frac, fps), dur)
