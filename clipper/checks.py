"""Startup checks: what's missing or stale, each with what to do about it."""
import datetime
import json
import shutil
import subprocess
import sys

from . import hw, media, models

YTDLP_STALE_DAYS = 45  # YouTube changes often; older yt-dlp versions start failing
MIN_FREE_GB = 10

INSTALL_FFMPEG = {"linux": "Install it with your package manager, e.g. `sudo pacman -S ffmpeg` or `sudo apt install ffmpeg`.",
                  "darwin": "Install it with Homebrew: `brew install ffmpeg`.",
                  "win32": "Install it with `winget install Gyan.FFmpeg`, then restart LocalClipper."}


def _claude_logged_in():
    """True / False, or None when this Claude Code version can't tell us."""
    try:
        r = subprocess.run([shutil.which("claude"), "auth", "status"], capture_output=True, text=True, timeout=20)
        return bool(json.loads(r.stdout).get("loggedIn"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def claude_terminal(install):
    """Opens a terminal that installs Claude Code (official installer) and/or starts it to log in."""
    if sys.platform == "win32":
        exe = r'& "$env:USERPROFILE\.local\bin\claude.exe"' if install else "claude"
        cmd = ("irm https://claude.ai/install.ps1 -UseBasicParsing | iex; " if install else "") + exe
        subprocess.Popen(["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
    elif sys.platform == "darwin":
        cmd = ("curl -fsSL https://claude.ai/install.sh | bash && ~/.local/bin/claude" if install else "claude")
        subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{cmd}"',
                          "-e", 'tell application "Terminal" to activate'])
    else:
        term = next((t for t in ("x-terminal-emulator", "xdg-terminal-exec", "gnome-terminal", "konsole", "foot", "alacritty")
                     if shutil.which(t)), None)
        cmd = ("curl -fsSL https://claude.ai/install.sh | bash && ~/.local/bin/claude" if install else "claude")
        if not term:
            raise RuntimeError(f"Open a terminal and run: {cmd}")
        subprocess.Popen([term, "-e", "bash", "-c", cmd + "; exec bash"])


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
        add("claude-install", "error", "Claude Code not found",
            "Click Install: a terminal opens, installs Claude Code and starts it so you can log in with your Claude account.")
    elif _claude_logged_in() is False:
        add("claude-login", "error", "Claude Code is not logged in", "Click Log in: a terminal opens Claude Code, log in with your Claude account there.")
    else:
        add("claude", "ok", "Claude Code found and logged in")

    if models.whisper_ready(model, force_cpu):
        add("whisper", "ok", f"Whisper {model} downloaded")
    else:
        add("whisper", "info", f"Whisper {model} not downloaded yet",
            "It downloads on the first job. To get it now, use Download under Settings → Whisper models.")

    if not force_cpu and hw.cuda_missing():
        add("cuda", "info", "NVIDIA GPU found, CUDA libraries not downloaded yet",
            f"They download on the first job (about {hw.CUDA_MB / 1000:.1f} GB), so transcription runs on the GPU.")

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
