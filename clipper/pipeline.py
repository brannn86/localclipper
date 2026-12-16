"""Project folders and the resumable pipeline: download → audio → transcribe → pick → render.

Each step writes its file into the project folder and is skipped when that file exists.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from . import edit, kits, media, pick, render, sfx, tags, track, transcribe
from .progress import Progress

NEEDS_PREVIEW = sys.platform == "linux"  # Linux webview (Qt) can't play H.264: editor uses VP9 previews
ROOT = Path(os.environ.get("LOCALCLIPPER_HOME", Path.home() / "LocalClipper"))

DEFAULTS = {"clips": 8, "min_len": 30, "max_len": 60, "model": "large-v3-turbo", "lang": None,
            "formats": ["9x16"], "safe": "TikTok", "claude_model": "sonnet", "guide": "", "sfx": True, "kit": None, "force_cpu": False}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    tmp = Path(path).with_suffix(".tmp")  # write-then-rename: a crash never leaves half a file
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def presets():
    """Instruction presets: built-ins plus the user's own (presets.json). User entries win by name."""
    f = ROOT / "presets.json"
    return {**pick.PRESETS, **(read_json(f) if f.exists() else {})}


def save_presets(user):
    ROOT.mkdir(parents=True, exist_ok=True)
    write_json(ROOT / "presets.json", user)


def is_url(s):
    return re.match(r"https?://", s) is not None


def new_project(source, **settings):
    name = source.rstrip("/").split("/")[-1] if is_url(source) else Path(source).stem
    slug = re.sub(r"[^\w-]+", "-", name)[-40:].strip("-") or "project"
    if not is_url(source) and not Path(source).is_file():
        raise FileNotFoundError(source)
    d = ROOT / "projects" / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
    d.mkdir(parents=True)
    write_json(d / "project.json", {"source": source, "title": name, "settings": {**DEFAULTS, **settings}})
    return d


def run(d, on_update=print):
    d = Path(d)
    proj = read_json(d / "project.json")
    st = proj["settings"]
    src = d / ("source.mp4" if is_url(proj["source"]) else "source" + Path(proj["source"]).suffix.lower())
    have = lambda f: (d / f).exists()
    clips = read_json(d / "clips.json") if have("clips.json") else None

    steps = [s for s, need in [("download", not src.exists()), ("audio", not have("audio.wav")),
                               ("tags", not have("tags.json")),
                               ("transcribe", not have("transcript.json")), ("pick", clips is None),
                               # sfx None = waiting for the write pass (old projects have no key: left alone)
                               ("write", clips is None or any("sfx" in c and c["sfx"] is None for c in clips)),
                               # every format: tracking also finds leftover camera-shot frames at clip edges
                               ("track", clips is None or any("framing" not in c for c in clips)),
                               ("preview", NEEDS_PREVIEW), ("render", True)] if need]
    prog = Progress(steps, on_update)

    if not src.exists():
        tmp = src.with_name("download.mp4")
        if is_url(proj["source"]):
            prog.update("download", 0, "Downloading video")
            proj["title"] = media.download(proj["source"], tmp, lambda f: prog.update("download", f, "Downloading video"))
        else:
            prog.update("download", 0, "Copying video")
            media.copy_local(proj["source"], tmp)
        os.replace(tmp, src)
        write_json(d / "project.json", proj)
    info = media.probe(src)
    dur = info["duration"]
    if proj.get("duration") != dur:
        proj["duration"] = dur
        write_json(d / "project.json", proj)

    if not have("audio.wav"):
        media.extract_audio(src, d / "audio.tmp.wav", dur, lambda f: prog.update("audio", f, "Extracting audio"))
        os.replace(d / "audio.tmp.wav", d / "audio.wav")

    if not have("tags.json"):
        label = "Detecting laughter, applause and music"
        prog.update("tags", 0, label)
        write_json(d / "tags.json", tags.detect(transcribe.load_wav(d / "audio.wav"), lambda f: prog.update("tags", f, label)))

    if not have("transcript.json"):
        label = f"Transcribing with {st['model']}"
        prog.update("transcribe", 0, label)
        t = transcribe.transcribe(d / "audio.wav", dur, st["model"], st["lang"],
                                  lambda f: prog.update("transcribe", f, label), st["force_cpu"])
        write_json(d / "transcript.json", t)
    transcript = read_json(d / "transcript.json")
    transcript["tags"] = read_json(d / "tags.json")  # in memory only: Claude sees them next to the words

    if clips is None:
        prog.update("pick", None, "Picking moments with Claude")
        clips = pick.pick(transcript, st["clips"], st["min_len"], st["max_len"], st["claude_model"],
                          st.get("guide", ""))  # .get: projects made before instructions existed
        for c in clips:
            c["selected"], c["sfx"] = True, None
        write_json(d / "clips.json", clips)
        prog.update("pick", 1, "Picking moments with Claude")

    if any("sfx" in c and c["sfx"] is None for c in clips):
        names = list(sfx.library()) if st.get("sfx", True) else []
        label = "Writing hooks" + (" and adding sound effects" if names else "") + " with Claude"
        prog.update("write", None, label)
        pick.write([c for c in clips if "sfx" in c and c["sfx"] is None], transcript,  # updates in place
                   st["claude_model"], st.get("guide", ""), names)
        write_json(d / "clips.json", clips)
        prog.update("write", 1, label)

    size = (info["width"], info["height"])
    todo = [c for c in clips if "framing" not in c]
    for i, c in enumerate(todo):
        label = f"Tracking faces in clip {i + 1} of {len(todo)}"
        c["framing"] = track.track(src, c, *size, lambda x: prog.update("track", (i + x) / len(todo), label),
                                   info["fps"])
        write_json(d / "clips.json", clips)  # save per clip: a crash keeps finished tracking

    if NEEDS_PREVIEW:
        (d / "preview").mkdir(exist_ok=True)
        stale = lambda c: not (c.get("preview") and (d / c["preview"]["file"]).exists()
                               and c["preview"]["start"] <= c["start"] and c["end"] <= c["preview"]["end"])
        todo = [c for c in clips if stale(c)]
        if not todo:
            prog.skip("preview")
        for i, c in enumerate(todo):
            label = f"Making editor preview {i + 1} of {len(todo)}"
            c["preview"] = render.preview(src, c, dur, d / "preview", lambda x: prog.update("preview", (i + x) / len(todo), label))
            write_json(d / "clips.json", clips)
        prog.update("preview", 1, "Editor previews ready")

    out = d / "out"
    out.mkdir(exist_ok=True)
    jobs = [(c, f) for c in clips if c.get("selected", True) for f in st["formats"]
            if not (out / f"clip{c['id']:02d}_{f}.mp4").exists()]
    if not jobs:
        prog.skip("render")
    kit = kits.resolve(st.get("kit"))  # None: no kit, or it was deleted since
    for i, (c, f) in enumerate(jobs):
        label = f"Rendering clip {i + 1} of {len(jobs)}"
        render.render(src, c, transcript, out / f"clip{c['id']:02d}_{f}.mp4", f, kit, st["safe"],
                      lambda x: prog.update("render", (i + x) / len(jobs), label), st["force_cpu"], edit.options(st, c))
    prog.update("render", 1, "Done")
    return out
