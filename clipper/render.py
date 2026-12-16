"""ffmpeg render of one clip in one format."""
import os
from pathlib import Path

from . import hw, sfx, subs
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


def build_graph(framing, src_w, src_h, w, h, tail):
    """framing: segments relative to clip start. tail: filters after concat (subs, encoder upload)."""
    n = len(framing)
    parts = [f"[0:v]split={n}" + "".join(f"[i{k}]" for k in range(n)) if n > 1 else "[0:v]null[i0]"]
    for k, seg in enumerate(framing):
        parts.append(f"[i{k}]trim=start={seg['start']}:end={seg['end']},setpts=PTS-STARTPTS[t{k}]")
        parts.append(_segment_chain(seg, src_w, src_h, w, h, f"t{k}", f"s{k}"))
    parts.append("".join(f"[s{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0" + (f",{tail}" if tail else "") + "[vout]")
    return ";".join(parts)


def render(src, clip, transcript, out_path, fmt="9x16", style=None, safe="TikTok", on_frac=None, force_cpu=False,
           src_size=(1920, 1080)):
    w, h = FORMATS[fmt]
    dur = clip["end"] - clip["start"]
    out_path = Path(out_path)
    part = out_path.with_name(out_path.stem + ".part.mp4")  # never leave a half-written clip under the final name
    ass = out_path.with_suffix(".ass")
    ass.write_text(subs.build_ass(clip, transcript, w, h, style, safe), encoding="utf-8")

    enc = hw.encoder(force_cpu)
    # relative .ass name + cwd: avoids ffmpeg filter-path escaping (Windows drive colons)
    tail = ",".join(x for x in (f"ass={ass.name}", enc["vf"]) if x)
    if fmt == "9x16":
        framing = clip.get("framing") or [{"start": 0, "end": dur, "mode": "face", "x": 0.5}]
        graph = build_graph(framing, *src_size, w, h, tail)
    else:
        graph = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,{tail}[vout]"
    # short fades so the cut never clicks
    fades = f"afade=t=in:d=0.05,afade=t=out:st={max(0, dur - 0.2):.3f}:d=0.2"
    lib = sfx.library()
    # shortcut: renamed/deleted files are skipped; effects trimmed out of the clip too
    effects = [e for e in clip.get("sfx") or [] if e["name"] in lib and clip["start"] <= e["at"] < clip["end"]]
    inputs, audio = [], ["-map", "0:a?", "-af", fades]
    if effects:
        voice = sfx.mean_db(str(Path(src).resolve()), None, clip["start"], dur)
        for k, e in enumerate(effects, 1):
            inputs += ["-i", str(lib[e["name"]])]
            ms = max(0, round((e["at"] - clip["start"]) * 1000))
            graph += f";[{k}:a]volume={sfx.gain(lib[e['name']], voice, e.get('vol', 0)):.1f}dB,adelay={ms}:all=1[s{k}]"
        labels = "".join(f"[s{k}]" for k in range(1, len(effects) + 1))
        # normalize=0 keeps the voice at full level; the limiter catches an effect landing on a loud word
        graph += f";[0:a]{labels}amix=inputs={len(effects) + 1}:duration=first:normalize=0,alimiter=limit=0.95,{fades}[aout]"
        audio = ["-map", "[aout]"]
    run_ffmpeg([*enc["pre"], "-ss", f"{clip['start']:.3f}", "-t", f"{dur:.3f}", "-i", str(Path(src).resolve()), *inputs,
                "-filter_complex", graph, "-map", "[vout]", *audio, *enc["args"], "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", part.name],
               dur, on_frac, cwd=out_path.parent)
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
