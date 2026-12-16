"""Startup checks: what's missing or stale, each with what to do about it."""
import datetime
import json
import shutil
import subprocess
import sys

from . import media, models

YTDLP_STALE_DAYS = 45  # YouTube changes often; older yt-dlp versions start failing
MIN_FREE_GB = 10

INSTALL_FFMPEG = {"linux": "Install it with your package manager, e.g. `sudo pacman -S ffmpeg` or `sudo apt install ffmpeg`.",
                  "darwin": "Install it with Homebrew: `brew install ffmpeg`.",
                  "win32": "Install it with `winget install Gyan.FFmpeg`, then restart LocalClipper."}


def _claude_logged_in():
    """True / False, or None when this Claude Code version can't tell us."""
    try:
        r = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True, timeout=20)
        return bool(json.loads(r.stdout).get("loggedIn"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def run(model, root, force_cpu=False, today=None):
    """[{id, level: ok|info|warn|error, title, text}]. error = a job would fail; warn = it might."""
    out = []
    add = lambda id, level, title, text="": out.append({"id": id, "level": level, "title": title, "text": text})

    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        add("ffmpeg", "error", f"{' and '.join(missing)} not found", INSTALL_FFMPEG.get(sys.platform, INSTALL_FFMPEG["linux"]))
    else:
        add("ffmpeg", "ok", "ffmpeg found")

    if not shutil.which("claude"):
        add("claude", "error", "Claude Code not found",
            "Install Claude Code (claude.com/claude-code), then run `claude` once in a terminal and log in with your Claude account.")
    elif _claude_logged_in() is False:
        add("claude", "error", "Claude Code is not logged in", "Run `claude` once in a terminal and log in with your Claude account.")
    else:
        add("claude", "ok", "Claude Code found and logged in")

    if models.whisper_ready(model, force_cpu):
        add("whisper", "ok", f"Whisper {model} downloaded")
    else:
        add("whisper", "info", f"Whisper {model} not downloaded yet",
            "It downloads on the first job. To get it now, use Download under Settings → Whisper models.")

    v = media.ytdlp_version()
    try:
        age = ((today or datetime.date.today()) - datetime.date(*map(int, v.split(".")[:3]))).days
    except ValueError:
        age = 0
    if age > YTDLP_STALE_DAYS:
        add("ytdlp", "warn", f"yt-dlp is {age} days old ({v})", "YouTube links may fail to download. Update it in Settings.")
    else:
        add("ytdlp", "ok", f"yt-dlp {v}")

    root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(root).free / 1e9
    if free < MIN_FREE_GB:
        add("disk", "warn", f"Only {free:.0f} GB free", f"A long video with its clips can need several GB in {root}.")
    else:
        add("disk", "ok", f"{free:.0f} GB free")
    return out
