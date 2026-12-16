"""Model files: whether they are on disk, and downloading them with byte progress."""
import hashlib
import io
import urllib.request

from . import hw

FW_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]  # = faster_whisper.download_model


def fetch(url, sha, on_frac=None):
    """url → bytes, checked against sha256 (models, yt-dlp updates). on_frac(0..1) while downloading."""
    buf = bytearray()
    with urllib.request.urlopen(url, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            buf += chunk
            if on_frac and total:
                on_frac(len(buf) / total)
    if hashlib.sha256(buf).hexdigest() != sha:
        raise RuntimeError(f"Download is corrupted (checksum mismatch): {url}")
    return bytes(buf)


def _whisper_repo(model, force_cpu=False):
    if hw.whisper_backend(force_cpu)[0] == "mlx":
        from .transcribe import MLX_REPOS
        return MLX_REPOS[model], None
    from faster_whisper.utils import _MODELS
    return _MODELS[model], FW_FILES


def whisper_ready(model, force_cpu=False):
    from huggingface_hub import snapshot_download
    repo, allow = _whisper_repo(model, force_cpu)
    try:
        snapshot_download(repo, allow_patterns=allow, local_files_only=True)
        return True
    except Exception:  # not in the cache (or only partly)
        return False


def whisper_download(model, on_frac=None, force_cpu=False):
    """Into the Hugging Face cache, where faster-whisper / mlx-whisper look for it."""
    from huggingface_hub import snapshot_download
    from tqdm import tqdm

    class Bar(tqdm):  # huggingface_hub reports bytes through tqdm: catch them, print nothing
        def __init__(self, *a, **k):
            super().__init__(*a, **{**k, "file": io.StringIO()})

        def update(self, n=1):
            r = super().update(n)
            if on_frac and self.unit == "B" and self.total:
                on_frac(min(self.n / self.total, 1.0))
            return r

    repo, allow = _whisper_repo(model, force_cpu)
    snapshot_download(repo, allow_patterns=allow, tqdm_class=Bar)
