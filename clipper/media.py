"""Download, ffmpeg helpers (probe, audio extraction, progress parsing)."""
import json
import shutil
import subprocess
from pathlib import Path


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    return {"duration": float(info["format"]["duration"]),
            "width": v and v["width"], "height": v and v["height"],
            "audio": any(s["codec_type"] == "audio" for s in info["streams"])}


def run_ffmpeg(args, duration, on_frac=None, cwd=None):
    """Runs ffmpeg, calling on_frac(0..1) from its -progress output. Raises with ffmpeg's error text."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd)
    try:
        for line in p.stdout:
            if on_frac and line.startswith("out_time_us=") and line[12:].strip().isdigit():
                on_frac(min(1.0, int(line[12:]) / 1e6 / duration))
    except BaseException:  # cancelled from on_frac: don't leave ffmpeg running
        p.kill()
        p.wait()
        raise
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {err.strip()[-800:]}")


def extract_audio(src, dst, duration, on_frac=None):
    run_ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)], duration, on_frac)


def download(url, dst, on_frac=None):
    """YouTube (or any yt-dlp site) → dst (.mp4), max 1080p. Returns the video title."""
    import yt_dlp

    def hook(d):
        if on_frac and d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_frac(d["downloaded_bytes"] / total)

    dst = Path(dst)
    opts = {"format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b",
            "merge_output_format": "mp4", "outtmpl": str(dst.with_suffix(".%(ext)s")),
            "progress_hooks": [hook], "quiet": True, "no_warnings": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    if not dst.exists():
        raise RuntimeError("Download finished but no .mp4 was produced")
    return info.get("title") or url


def copy_local(src, dst):
    shutil.copy2(src, dst)
