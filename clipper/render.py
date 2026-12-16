"""ffmpeg render of one clip in one format."""
import os
import shutil
from pathlib import Path

from . import hw, media, sfx, subs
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


XFADE = 0.3        # seconds of crossfade into the intro and out to the outro
MUSIC_BELOW = 18.0  # dB under the voice for kit background music (before the kit's own offset)
NORM_A = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def brand(kit, clip, fmt):
    """What this render gets from the kit after the clip's own switches (editor Style tab)."""
    if not kit:
        return {"style": None, "logo": None, "intro": None, "outro": None, "music": None}
    on = {"logo": True, "intro": True, "outro": True, "music": True, **(clip.get("brand") or {})}
    style = {k: kit[k] for k in ("font", "color", "highlight", "outline", "uppercase")}
    if (clip.get("brand") or {}).get("highlight"):
        style["highlight"] = clip["brand"]["highlight"]
    vertical = fmt == "9x16"  # intro/outro are vertical videos: landscape renders go without
    return {"style": style, "logo": on["logo"] and kit["logo"],
            "intro": vertical and on["intro"] and kit["intro"], "outro": vertical and on["outro"] and kit["outro"],
            "music": on["music"] and kit["music"]}


def render(src, clip, transcript, out_path, fmt="9x16", kit=None, safe="TikTok", on_frac=None, force_cpu=False,
           src_size=(1920, 1080)):
    """kit: kits.resolve() result or None."""
    w, h = FORMATS[fmt]
    dur = clip["end"] - clip["start"]
    out_path = Path(out_path)
    part = out_path.with_name(out_path.stem + ".part.mp4")  # never leave a half-written clip under the final name
    ass = out_path.with_suffix(".ass")
    b = brand(kit, clip, fmt)
    ass.write_text(subs.build_ass(clip, transcript, w, h, b["style"], safe), encoding="utf-8")
    sub = f"ass={ass.name}"  # relative name + cwd: avoids ffmpeg filter-path escaping (Windows drive colons)
    if kit and kit["font_file"]:
        fonts = out_path.parent.parent / "fonts"  # project folder: keeps out/ to just the clips
        fonts.mkdir(exist_ok=True)
        shutil.copyfile(kit["font_file"], fonts / kit["font_file"].name)
        sub += ":fontsdir=../fonts"  # relative for the same Windows-path reason as the .ass

    ins = [["-ss", f"{clip['start']:.3f}", "-t", f"{dur:.3f}", "-i", str(Path(src).resolve())]]

    def add(*args):
        ins.append(list(args))
        return len(ins) - 1

    # --- video: framing (or letterbox) → subtitles → logo
    if fmt == "9x16":
        framing = clip.get("framing") or [{"start": 0, "end": dur, "mode": "face", "x": 0.5}]
        g = [build_graph(framing, *src_size, w, h, sub).replace("[vout]", "[vm]")]
    else:
        g = [f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,{sub}[vm]"]
    if b["logo"]:
        k = add("-i", str(b["logo"]))
        z = subs.SAFE_ZONES[safe if fmt == "9x16" else "none"]
        lw = _even(w * kit["logo_size"])
        x = f"{round(w * z['left'])}" if kit["logo_pos"] == "top-left" else f"W-w-{round(w * z['right'])}"
        g.append(f"[{k}:v]scale={lw}:-2,format=rgba,colorchannelmixer=aa={kit['logo_opacity']:.2f}[lg];"
                 f"[vm][lg]overlay={x}:{round(h * z['top'])}[vl]")
        v = "vl"
    else:
        v = "vm"

    # --- audio: voice + sound effects + kit music, then short fades so the cut never clicks
    fades = f"afade=t=in:d=0.05,afade=t=out:st={max(0, dur - 0.2):.3f}:d=0.2"
    lib = sfx.library()
    # shortcut: renamed/deleted files are skipped; effects trimmed out of the clip too
    effects = [e for e in clip.get("sfx") or [] if e["name"] in lib and clip["start"] <= e["at"] < clip["end"]]
    extra = []
    if effects or b["music"]:
        voice = sfx.mean_db(str(Path(src).resolve()), None, clip["start"], dur)
    for e in effects:
        k = add("-i", str(lib[e["name"]]))
        ms = max(0, round((e["at"] - clip["start"]) * 1000))
        g.append(f"[{k}:a]{NORM_A},volume={sfx.gain(lib[e['name']], voice, e.get('vol', 0)):.1f}dB,adelay={ms}:all=1[x{k}]")
        extra.append(f"[x{k}]")
    if b["music"]:
        k = add("-stream_loop", "-1", "-i", str(b["music"]))  # loops a song shorter than the clip
        p = Path(b["music"])
        gain = voice - MUSIC_BELOW - sfx.mean_db(str(p), p.stat().st_mtime) + kit["music_vol"]
        # shortcut: steady level under the voice, no ducking; add sidechaincompress if music fights the speech
        g.append(f"[{k}:a]{NORM_A},atrim=0:{dur:.3f},volume={gain:.1f}dB,afade=t=in:d=0.5,"
                 f"afade=t=out:st={max(0, dur - 1):.3f}:d=1[x{k}]")
        extra.append(f"[x{k}]")
    if extra:
        # normalize=0 keeps the voice at full level; the limiter catches an effect landing on a loud word
        # every input in one format first: amix given mono + stereo raises the voice ~3 dB
        g.append(f"[0:a]{NORM_A}[v0];[v0]{''.join(extra)}amix=inputs={len(extra) + 1}:duration=first:normalize=0,"
                 f"alimiter=limit=0.95:level=0,{fades}[am]")
    else:
        g.append(f"[0:a]{fades}[am]")

    # --- intro/outro: crossfade the pieces together (all normalised to the same size, rate and audio format)
    total = dur
    pieces = [x for x in (b["intro"], "clip", b["outro"]) if x]
    if len(pieces) > 1:
        vs, as_, ds = [], [], []
        for i, f in enumerate(pieces):
            if f == "clip":
                g.append(f"[{v}]fps=30,format=yuv420p,settb=AVTB[pv{i}];[am]{NORM_A}[pa{i}]")
                ds.append(dur)
            else:
                info = media.probe(f)
                k = add("-i", str(f))
                g.append(f"[{k}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                         f"setsar=1,fps=30,format=yuv420p,settb=AVTB[pv{i}]")
                g.append(f"[{k}:a]{NORM_A}[pa{i}]" if info["audio"] else
                         f"anullsrc=r=48000:cl=stereo,atrim=0:{info['duration']:.3f},{NORM_A}[pa{i}]")
                ds.append(info["duration"])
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
