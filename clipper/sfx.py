"""The user's sound effect library: ~/LocalClipper/sfx/<description>.mp3, subfolders allowed."""
import functools
import re
import subprocess
from pathlib import Path

EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}
BELOW_VOICE = 3.0  # dB under the clip's average voice level: present but not louder than the talking
MIN_GAP = 6.0      # seconds between effects: more than this feels spammy


def folder():
    from .pipeline import ROOT  # lazy: pipeline imports render, which imports this
    return ROOT / "sfx"


def library():
    """{name: path}; the name (file name without extension, with subfolder) is what Claude reads."""
    d = folder()
    if not d.is_dir():
        return {}
    return {p.relative_to(d).with_suffix("").as_posix(): p
            for p in sorted(d.rglob("*")) if p.suffix.lower() in EXTS and p.is_file()}


@functools.lru_cache(maxsize=256)
def mean_db(path, mtime=None, start=0.0, dur=None):  # mtime only busts the cache when the file changes
    cut = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}"] if dur else []
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *cut, "-i", str(path), "-vn", "-af", "volumedetect",
                        "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr)
    return float(m.group(1)) if m else -20.0


def gain(path, voice_db, vol=0.0):
    """dB that puts an effect just under the voice, plus the user's per-effect offset."""
    p = Path(path)
    return voice_db - BELOW_VOICE - mean_db(str(p), p.stat().st_mtime) + vol


def thin(effects, start, end):
    """Keep effects inside the clip, at least MIN_GAP apart (earliest wins)."""
    out = []
    for e in sorted(effects, key=lambda e: e["at"]):
        if start <= e["at"] < end - 0.3 and (not out or e["at"] - out[-1]["at"] >= MIN_GAP):
            out.append(e)
    return out
