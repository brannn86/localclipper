"""Hardware detection: transcription backend and the fastest working video encoder.

Run `uv run python -m clipper.hw` on each machine as a smoke test.
"""
import functools
import os
import platform
import subprocess
import sys
from pathlib import Path

APPLE_SILICON = sys.platform == "darwin" and platform.machine() == "arm64"

# Tried in order; the first that encodes a test frame wins.
# pre: args before -i, vf: filter appended to the graph, args: codec settings.
ENCODERS = [
    {"name": "h264_nvenc", "pre": [], "vf": "", "args": ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21", "-b:v", "0"]},
    {"name": "h264_videotoolbox", "pre": [], "vf": "", "args": ["-c:v", "h264_videotoolbox", "-b:v", "10M"]},
    {"name": "h264_qsv", "pre": [], "vf": "", "args": ["-c:v", "h264_qsv", "-global_quality", "22"]},
    {"name": "h264_vaapi", "pre": ["-vaapi_device", "/dev/dri/renderD128"], "vf": "format=nv12,hwupload",
     "args": ["-c:v", "h264_vaapi", "-qp", "22"]},
    {"name": "libx264", "pre": [], "vf": "", "args": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]},
]


def _encoder_works(enc):
    vf = ["-vf", enc["vf"]] if enc["vf"] else []
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", *enc["pre"],
           "-f", "lavfi", "-i", "color=c=black:s=320x240:d=0.2", "-frames:v", "3", *vf, *enc["args"], "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@functools.cache
def encoder(force_cpu=False):
    for enc in ENCODERS:
        if force_cpu and enc["name"] != "libx264":
            continue
        if _encoder_works(enc):
            return enc
    raise RuntimeError("ffmpeg cannot encode H.264. Is ffmpeg installed and on PATH?")


def _add_nvidia_dll_dirs():
    """pip-installed cuBLAS/cuDNN (the `cuda` extra) are not on the loader path by default."""
    try:
        import nvidia
    except ImportError:
        return
    for base in nvidia.__path__:
        for lib in Path(base).glob("*/lib") if sys.platform != "win32" else Path(base).glob("*/bin"):
            if sys.platform == "win32":
                os.add_dll_directory(str(lib))
            else:
                # shortcut: preloads by path because LD_LIBRARY_PATH can't change after start; upgrade if ctranslate2 still can't find them
                import ctypes
                for so in sorted(lib.glob("lib*.so*")):
                    try:
                        ctypes.CDLL(str(so), mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass


@functools.cache
def whisper_backend(force_cpu=False):
    """Returns (backend, device, compute_type)."""
    if APPLE_SILICON and not force_cpu:
        return ("mlx", "metal", "float16")
    if not force_cpu:
        _add_nvidia_dll_dirs()
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return ("faster-whisper", "cuda", "float16")
    return ("faster-whisper", "cpu", "int8")


def summary(force_cpu=False):
    b, dev, ct = whisper_backend(force_cpu)
    return {"platform": f"{platform.system()} {platform.machine()}", "whisper": b, "device": dev,
            "compute_type": ct, "encoder": encoder(force_cpu)["name"]}


if __name__ == "__main__":
    info = summary()
    for k, v in info.items():
        print(f"{k:>13}: {v}")
    if info["device"] == "cuda":
        # Blackwell (RTX 50xx) check: actually run a tiny model on the GPU.
        from faster_whisper import WhisperModel
        import numpy as np
        m = WhisperModel("tiny", device="cuda", compute_type="float16")
        list(m.transcribe(np.zeros(16000, dtype=np.float32))[0])
        print("  cuda test: OK")
