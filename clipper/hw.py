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


# cuBLAS/cuDNN for faster-whisper on NVIDIA. Installed builds download them on first use (~1.3 GB);
# shortcut: fixed versions (CUDA 12 + cuDNN 9, what ctranslate2 4.x needs); cublas 12.9.2.10 is the newest
# with a Windows wheel. Check both still exist for win_amd64 + manylinux x86_64 before bumping.
CUDA_WHEELS = {"nvidia-cublas-cu12": "12.9.2.10", "nvidia-cudnn-cu12": "9.29.0.40"}
CUDA_MB = 1300


def _cuda_dir():
    from .pipeline import ROOT  # late import: pipeline imports this module
    return ROOT / "cuda"


def _nvidia_lib_dirs():
    """Library folders of pip-style nvidia packages: the venv's (`cuda` extra) and the downloaded ones."""
    bases = list(_cuda_dir().glob("*/nvidia"))
    try:
        import nvidia
        bases += [Path(p) for p in nvidia.__path__]
    except ImportError:
        pass
    sub = "bin" if sys.platform == "win32" else "lib"
    return [d for b in bases if b.is_dir() for d in b.glob(f"*/{sub}")]


def cuda_missing():
    """An NVIDIA GPU is there but cuBLAS isn't: faster-whisper would fail on it."""
    if APPLE_SILICON or sys.platform not in ("win32", "linux"):
        return False
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() == 0:
            return False
    except Exception:
        return False
    name = "cublas64_12.dll" if sys.platform == "win32" else "libcublas.so.12"
    return not any((d / name).exists() for d in _nvidia_lib_dirs())


def download_cuda(on_frac=None):
    from .models import wheel
    for i, (name, ver) in enumerate(CUDA_WHEELS.items()):  # one folder per wheel, each holding nvidia/<lib>/
        wheel(name, ver, _cuda_dir() / name, on_frac=on_frac and (lambda f, i=i: on_frac((i + f) / len(CUDA_WHEELS))))
    _add_nvidia_dll_dirs()


_added = set()


def _add_nvidia_dll_dirs():
    """pip-style cuBLAS/cuDNN are not on the loader path by default."""
    for lib in _nvidia_lib_dirs():
        if lib in _added:
            continue
        _added.add(lib)
        if sys.platform == "win32":
            os.add_dll_directory(str(lib))
            os.environ["PATH"] = str(lib) + os.pathsep + os.environ["PATH"]  # for DLLs that load DLLs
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
            ok = ctranslate2.get_supported_compute_types("cuda")  # older GPUs (GTX 10xx and before) lack fast float16
            return ("faster-whisper", "cuda", next(t for t in ("float16", "int8_float32", "float32") if t in ok))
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
        m = WhisperModel("tiny", device="cuda", compute_type=info["compute_type"])
        list(m.transcribe(np.zeros(16000, dtype=np.float32))[0])
        print("  cuda test: OK")
