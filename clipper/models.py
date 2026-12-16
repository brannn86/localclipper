"""Model files: whether they are on disk, and downloading them with byte progress."""
import hashlib
import io
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import hw

FW_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]  # = faster_whisper.download_model


def fetch(url, sha, on_frac=None, to=None):
    """url → bytes (or streamed into file `to`), checked against sha256. on_frac(0..1) while downloading."""
    h, buf, got = hashlib.sha256(), bytearray(), 0
    with urllib.request.urlopen(url, timeout=60) as r, (open(to, "wb") if to else _Null()) as f:
        total = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            h.update(chunk)
            got += len(chunk)
            f.write(chunk) if to else buf.extend(chunk)
            if on_frac and total:
                on_frac(got / total)
    if h.hexdigest() != sha:
        raise RuntimeError(f"Download is corrupted (checksum mismatch): {url}")
    return to or bytes(buf)


class _Null:
    __enter__ = lambda self: self
    __exit__ = lambda self, *a: None


def wheel(name, version, into, keep=None, on_frac=None):
    """A wheel for this platform from PyPI (sha256-checked), unpacked into folder `into` (replaced whole).
    version None = newest. keep: only unpack paths starting with this. Returns the version."""
    meta = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version + '/' if version else ''}json", timeout=30))
    fits = lambda f: (f.endswith("-none-any.whl") or (sys.platform == "win32" and f.endswith("win_amd64.whl"))
                      or (sys.platform == "linux" and "manylinux" in f and f.endswith("x86_64.whl")))
    w = next((u for u in meta["urls"] if u["packagetype"] == "bdist_wheel" and fits(u["filename"])), None)
    if not w:
        raise RuntimeError(f"No {name} {meta['info']['version']} download for this computer")
    into = Path(into)
    into.parent.mkdir(parents=True, exist_ok=True)
    tmp = into.with_name(into.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with tempfile.TemporaryDirectory(dir=into.parent) as t:
        f = fetch(w["url"], w["digests"]["sha256"], on_frac, Path(t) / "w.whl")
        with zipfile.ZipFile(f) as z:
            z.extractall(tmp, [n for n in z.namelist() if not keep or n.startswith(keep)])
    shutil.rmtree(into, ignore_errors=True)
    tmp.rename(into)
    return meta["info"]["version"]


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
