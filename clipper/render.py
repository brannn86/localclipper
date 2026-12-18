"""ffmpeg render of one clip in one format."""
import os
import shutil
from fractions import Fraction
from pathlib import Path

from . import edit, hw, kits, media, sfx, subs
from .media import run_ffmpeg

FORMATS = {"9x16": (1080, 1920), "16x9": (1920, 1080)}


def _even(v):
    return int(v) // 2 * 2


def _crop(src_w, src_h, cx, aspect, y_bias=0.35, max_h=None):
    """crop filter for a window of `aspect` (w/h) centered on cx (0..1), as large as the source allows."""
    ch = min(src_h, max_h or src_h, src_w / aspect)
    cw = _even(ch * aspect)
    ch = _even(ch)
    x = min(max(0, cx * src_w - cw / 2), src_w - cw)
    y = (src_h - ch) * y_bias  # shortcut: faces assumed in the upper-middle; upgrade by tracking face y too
    return f"crop={cw}:{ch}:{int(x)}:{int(y)}"


def _segment_chain(seg, src_w, src_h, w, h, inp, out):
    """filtergraph text turning stream `inp` into stream `out` (w x h) for one framing segment."""
    if seg["mode"] == "letterbox":  # landscape output: whole frame
        return f"[{inp}]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[{out}]"
    if seg["mode"] == "face":
        return f"[{inp}]{_crop(src_w, src_h, seg['x'], w / h)},scale={w}:{h},setsar=1[{out}]"
    if seg["mode"] == "split":
        hh = h // 2
        half = min(src_h, (src_w / 2) * hh / w)  # each face gets at most half the source width
        a, b = (_crop(src_w, src_h, seg[k], w / hh, max_h=half) for k in ("x", "x2"))
        return (f"[{inp}]split=2[{out}a][{out}b];[{out}a]{a},scale={w}:{hh}[{out}ta];"
                f"[{out}b]{b},scale={w}:{hh}[{out}tb];[{out}ta][{out}tb]vstack,setsar=1[{out}]")
    # wide: whole frame over a blurred, zoomed copy of itself
    return (f"[{inp}]split=2[{out}g][{out}f];"
            f"[{out}g]scale={w // 4}:{h // 4}:force_original_aspect_ratio=increase,crop={w // 4}:{h // 4},"
            f"boxblur=10:2,scale={w}:{h}[{out}bg];[{out}f]scale={w}:-2[{out}fg];"
            f"[{out}bg][{out}fg]overlay=(W-w)/2:(H-h)/2,setsar=1[{out}]")


ZOOM = 1.12  # punch-in scale


def plan(clip, pcs, framing, zooms, rate):
    """Frame-exact plan of a clip's video. pcs: edit.pieces() in source seconds.

    Returns (inputs, parts, snapped): inputs = source seek time per ffmpeg input (main clip first, then one
    per cold-open piece), parts = video pieces {inp, lo, hi (frame range in that input), seg, zoom, hold},
    snapped = [(start, end, kind, input)]: pcs moved onto the frame grid, so audio, subtitles and effects
    line up with the video exactly."""
    snap = lambda t: round(t * rate) / rate
    s0 = snap(clip["start"])
    inputs, parts, snapped = [s0], [], []
    head = framing[0].get("hold_head", 0) if framing and framing[0]["start"] <= 0 else 0
    tail = framing[-1].get("hold_tail", 0) if framing else 0
    for a, b, kind in pcs:
        if kind == "main":
            inp, ss = 0, s0
        else:  # cold open plays out of order: its own input, so the main one isn't buffered meanwhile
            inp, ss = len(inputs), snap(a)
            inputs.append(ss)
        f0, f1 = round((a - ss) * rate), round((b - ss) * rate)
        if f1 <= f0:
            continue
        snapped.append((ss + f0 / rate, ss + f1 / rate, kind, inp))
        # split where the framing or a punch-in changes (times relative to the clip start)
        cuts = {f0, f1}
        for t in [x for g in framing for x in (g["start"], g["end"])]:  # camera cuts: exact to the frame
            f = round((clip["start"] + t - ss) * rate)
            if f0 < f < f1:
                cuts.add(f)
        for t in [x for z in zooms for x in (z["start"], z["end"])]:
            f = round((clip["start"] + t - ss) * rate)
            if f0 + 2 < f < f1 - 2:  # a punch-in edge right at a piece edge would leave a 1-2 frame sliver
                cuts.add(f)
        edges = sorted(cuts)
        for lo, hi in zip(edges, edges[1:]):
            mid = ss + (lo + hi) / 2 / rate - clip["start"]  # seconds from the clip start
            seg = next((g for g in framing if g["start"] <= mid < g["end"]), framing[-1])
            # leftover frames of another camera shot at the clip's edges show the real shot's first/last frame
            hold = (round(head * rate), round((clip["end"] - tail - s0) * rate)) if inp == 0 and (head or tail) else None
            parts.append({"inp": inp, "lo": lo, "hi": hi, "seg": seg, "hold": hold,
                          "zoom": any(z["start"] <= mid < z["end"] for z in zooms)})
    return inputs, parts, snapped


def _frames(lo, hi, hold):
    """trim/tpad filters giving output frames lo..hi-1 of the input, with held frames clamped into [h0, h1)."""
    n = hi - lo
    if not hold:
        return f"trim=start_frame={lo}:end_frame={hi},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=2,trim=end_frame={n}"
    h0, h1 = hold
    h1 = max(h1, h0 + 1)
    rlo, rhi = max(lo, h0), min(hi, h1)
    if rhi <= rlo:  # entirely inside a held stretch: one frame, repeated
        f = h0 if hi <= h0 else h1 - 1
        return f"trim=start_frame={f}:end_frame={f + 1},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop={n + 2},trim=end_frame={n}"
    return (f"trim=start_frame={rlo}:end_frame={rhi},setpts=PTS-STARTPTS,"
            f"tpad=start_mode=clone:start={rlo - lo}:stop_mode=clone:stop={hi - rhi + 2},trim=end_frame={n}")


def video_graph(parts, n_inputs, fps, src_w, src_h, w, h):
    """Filtergraph lines producing [vc]: every part cropped/zoomed, concatenated in order."""
    g = []
    for i in range(n_inputs):
        k = [p for p in parts if p["inp"] == i]
        if k:
            g.append(f"[{i}:v]fps={fps},split={len(k)}" + "".join(f"[i{i}_{j}]" for j in range(len(k))))
    seen = {}
    for n, p in enumerate(parts):
        j = seen[p["inp"]] = seen.get(p["inp"], -1) + 1
        g.append(f"[i{p['inp']}_{j}]{_frames(p['lo'], p['hi'], p['hold'])}[t{n}]")
        g.append(_segment_chain(p["seg"], src_w, src_h, w, h, f"t{n}", f"s{n}"))
        if p["zoom"] and p["seg"]["mode"] != "split":
            zw, zh = _even(w / ZOOM), _even(h / ZOOM)
            g.append(f"[s{n}]crop={zw}:{zh}:{(w - zw) // 2}:{round((h - zh) * 0.35)},scale={w}:{h},setsar=1[z{n}]")
        else:
            g.append(f"[s{n}]null[z{n}]")
    g.append("".join(f"[z{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[vc]")
    return g


XFADE = 0.3        # seconds of crossfade into the intro and out to the outro
LUFS = -14.0       # loudness TikTok/Reels/Shorts normalise to
PEAK = 0.891       # limiter ceiling, -1 dBTP
MUSIC_BELOW = 18.0  # dB under the voice for kit background music (before the kit's own offset)
NORM_A = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def brand(kit, clip, fmt):
    """What this render gets from the kit after the clip's own switches (editor Style tab)."""
    over = clip.get("brand") or {}
    layout = {k: over[k] for k in ("sub_size", "sub_y") if over.get(k) is not None}
    if not kit:
        return {"style": layout or None, "logo": None, "intro": None, "outro": None, "music": None}
    on = {"logo": True, "intro": True, "outro": True, "music": True, **over}
    style = {k: kit[k] for k in ("font", "color", "highlight", "outline", "uppercase", "sub_size", "sub_y")} | layout
    if over.get("highlight"):
        style["highlight"] = over["highlight"]
    vertical = fmt == "9x16"  # intro/outro are vertical videos: landscape renders go without
    at = [kits.clamp(over[k] if over.get(k) is not None else kit[k], 0, 1) for k in ("logo_x", "logo_y")]
    return {"style": style, "logo": on["logo"] and kit["logo"], "logo_at": at,
            "intro": vertical and on["intro"] and kit["intro"], "outro": vertical and on["outro"] and kit["outro"],
            "music": on["music"] and kit["music"]}


def _gain(path, start=0.0, dur=None):
    """dB that brings a file (or a stretch of it) to LUFS; 0 for silence. Capped so noise isn't blown up."""
    p = Path(path)
    i = media.loudness(str(p.resolve()), p.stat().st_mtime, start, dur)
    return 0.0 if i is None else max(-12.0, min(15.0, LUFS - i))


def render(src, clip, transcript, out_path, fmt="9x16", kit=None, safe="TikTok", on_frac=None, force_cpu=False,
           opts=None):
    """kit: kits.resolve() result or None. opts: edit.options() (cold open, punch-ins)."""
    opts = opts or {}
    w, h = FORMATS[fmt]
    src = Path(src).resolve()
    info = media.probe(src)
    rate = float(Fraction(info["fps"]))
    dur = clip["end"] - clip["start"]
    pcs = edit.pieces(clip, opts)
    framing = clip.get("framing") or [{"start": 0, "end": dur, "mode": "face", "x": 0.5}]
    if fmt != "9x16":  # landscape shows the whole frame, but keeps the frozen edge frames from tracking
        holds = {"hold_head": framing[0].get("hold_head", 0), "hold_tail": framing[-1].get("hold_tail", 0)}
        framing = [{"start": 0, "end": dur, "mode": "letterbox", **holds}]
    zooms = [{"start": z["start"] - clip["start"], "end": z["end"] - clip["start"]}
             for z in clip.get("zooms") or []] if opts.get("zoom", True) else []
    inputs, parts, snapped = plan(clip, pcs, framing, zooms, rate)
    pcs = [x[:3] for x in snapped]
    total = sum(b - a for a, b, _ in pcs)

    out_path = Path(out_path)
    part = out_path.with_name(out_path.stem + ".part.mp4")  # never leave a half-written clip under the final name
    ass = out_path.with_suffix(".ass")
    b = brand(kit, clip, fmt)
    ass.write_text(subs.build_ass(clip, transcript, w, h, b["style"], safe, pcs), encoding="utf-8")
    sub = f"ass={ass.name}"  # relative name + cwd: avoids ffmpeg filter-path escaping (Windows drive colons)
    if kit and kit["font_file"]:
        fonts = out_path.parent.parent / "fonts"  # project folder: keeps out/ to just the clips
        fonts.mkdir(exist_ok=True)
        shutil.copyfile(kit["font_file"], fonts / kit["font_file"].name)
        sub += ":fontsdir=../fonts"  # relative for the same Windows-path reason as the .ass

    # main clip, then cold-open pieces, each seeked separately
    ends = [max([b for a, b, k, i in snapped if i == 0], default=clip["end"])] + [b for a, b, k, i in snapped if i]
    ins = [["-ss", f"{ss:.4f}", "-t", f"{e - ss + 1:.3f}", "-i", str(src)] for ss, e in zip(inputs, ends)]

    def add(*args):
        ins.append(list(args))
        return len(ins) - 1

    # --- video: frame-exact pieces (framing, punch-ins, held edge frames) → subtitles → logo
    g = video_graph(parts, len(inputs), info["fps"], info["width"], info["height"], w, h)
    g.append(f"[vc]{sub}[vm]")
    if b["logo"]:
        k = add("-i", str(b["logo"]))
        lw = _even(w * kit["logo_size"])
        lx, ly = b["logo_at"]
        g.append(f"[{k}:v]scale={lw}:-2,format=rgba,colorchannelmixer=aa={kit['logo_opacity']:.2f}[lg];"
                 f"[vm][lg]overlay={round(w * lx)}-w/2:{round(h * ly)}[vl]")
        v = "vl"
    else:
        v = "vm"

    # --- audio: the same pieces (10 ms fades where pieces join), then effects and music, loudness, limiter
    counts = {}
    for *_, i in snapped:
        counts[i] = counts.get(i, 0) + 1
    for i, n in counts.items():
        g.append(f"[{i}:a]{NORM_A},asplit={n}" + "".join(f"[r{i}_{j}]" for j in range(n)))
    order, seen = [], {}
    for a, b2, _, i in snapped:
        j = seen[i] = seen.get(i, -1) + 1
        lo, hi = a - inputs[i], b2 - inputs[i]
        g.append(f"[r{i}_{j}]atrim=start={lo:.4f}:end={hi:.4f},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:d=0.01,afade=t=out:st={max(0, hi - lo - 0.01):.4f}:d=0.01[ap{len(order)}]")
        order.append(f"[ap{len(order)}]")
    g.append("".join(order) + f"concat=n={len(order)}:v=0:a=1[av]")

    lib = sfx.library()
    # shortcut: renamed/deleted files are skipped; effects trimmed out of the clip too
    effects = [(e, t) for e in clip.get("sfx") or [] if e["name"] in lib for t in edit.place(pcs, e["at"])]
    extra = []
    if effects or b["music"]:
        voice = sfx.mean_db(str(src), None, clip["start"], dur)
    for e, t in effects:
        k = add("-i", str(lib[e["name"]]))
        g.append(f"[{k}:a]{NORM_A},volume={sfx.gain(lib[e['name']], voice, e.get('vol', 0)):.1f}dB,"
                 f"adelay={max(0, round(t * 1000))}:all=1[x{k}]")
        extra.append(f"[x{k}]")
    if b["music"]:
        k = add("-stream_loop", "-1", "-i", str(b["music"]))  # loops a song shorter than the clip
        p = Path(b["music"])
        gain = voice - MUSIC_BELOW - sfx.mean_db(str(p), p.stat().st_mtime) + kit["music_vol"]
        # shortcut: steady level under the voice, no ducking; add sidechaincompress if music fights the speech
        g.append(f"[{k}:a]{NORM_A},atrim=0:{total:.3f},volume={gain:.1f}dB,afade=t=in:d=0.5,"
                 f"afade=t=out:st={max(0, total - 1):.3f}:d=1[x{k}]")
        extra.append(f"[x{k}]")
    mix = f"[av]{''.join(extra)}amix=inputs={len(extra) + 1}:duration=first:normalize=0," if extra else "[av]"
    # every input is NORM_A'd first: amix given mono + stereo raises the voice ~3 dB
    g.append(f"{mix}volume={_gain(src, clip['start'], dur):.1f}dB,alimiter=limit={PEAK}:level=0,"
             f"afade=t=in:d=0.05,afade=t=out:st={max(0, total - 0.2):.3f}:d=0.2[am]")

    # --- intro/outro: crossfade the pieces together (all normalised to the same size, rate and audio format)
    pieces = [x for x in (b["intro"], "clip", b["outro"]) if x]
    if len(pieces) > 1:
        vs, as_, ds = [], [], []
        for i, f in enumerate(pieces):
            if f == "clip":
                g.append(f"[{v}]fps=30,format=yuv420p,settb=AVTB[pv{i}];[am]{NORM_A}[pa{i}]")
                ds.append(total)
            else:
                fi = media.probe(f)
                k = add("-i", str(f))
                g.append(f"[{k}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                         f"setsar=1,fps=30,format=yuv420p,settb=AVTB[pv{i}]")
                g.append(f"[{k}:a]{NORM_A},volume={_gain(f):.1f}dB,alimiter=limit={PEAK}:level=0[pa{i}]" if fi["audio"]
                         else f"anullsrc=r=48000:cl=stereo,atrim=0:{fi['duration']:.3f},{NORM_A}[pa{i}]")
                ds.append(fi["duration"])
            vs.append(f"[pv{i}]")
            as_.append(f"[pa{i}]")
        cv, ca, off = vs[0], as_[0], ds[0]
        for i in range(1, len(pieces)):
            g.append(f"{cv}{vs[i]}xfade=transition=fade:duration={XFADE}:offset={off - XFADE:.3f}[cv{i}]")
            g.append(f"{ca}{as_[i]}acrossfade=d={XFADE}[ca{i}]")
            cv, ca, off = f"[cv{i}]", f"[ca{i}]", off + ds[i] - XFADE
        v, a, total = cv[1:-1], ca[1:-1], off
    else:
        a = "am"

    enc = hw.encoder(force_cpu)
    g.append(f"[{v}]{enc['vf'] or 'null'}[vout]")
    run_ffmpeg([*enc["pre"], *[x for i in ins for x in i], "-filter_complex", ";".join(g),
                "-map", "[vout]", "-map", f"[{a}]", *enc["args"], "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", part.name], total, on_frac, cwd=out_path.parent)
    os.replace(part, out_path)
    return out_path


PREVIEW_MARGIN = 20  # seconds of extra video around a clip, so the editor can trim outward


def preview(src, clip, duration, out_dir, on_frac=None):
    """Small VP9 copy of the clip range for the editor. Linux only: the Qt web view can't play H.264."""
    start, end = max(0.0, clip["start"] - PREVIEW_MARGIN), min(duration, clip["end"] + PREVIEW_MARGIN)
    out = Path(out_dir) / f"clip{clip['id']:02d}.webm"
    part = out.with_suffix(".part.webm")
    run_ffmpeg(["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(Path(src).resolve()), "-vf", "scale=-2:480",
                "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", "-b:v", "1M",
                "-c:a", "libopus", "-b:a", "64k", str(part)], end - start, on_frac)
    os.replace(part, out)
    return {"file": f"preview/{out.name}", "start": round(start, 2), "end": round(end, 2)}
