# PyInstaller spec for LocalClipper. Built by packaging/build_windows.ps1; also builds on Linux/macOS for testing.
# Output: dist/LocalClipper/ with LocalClipper(.exe) (the app) and LocalClipper-cli(.exe) (console, `--cli ...`).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

root = Path(SPECPATH).parent
datas = [(str(root / "ui" / "dist"), "ui/dist")] + copy_metadata("yt-dlp")  # media.ytdlp_version reads it
binaries = []
hidden = collect_submodules("clipper") + collect_submodules("yt_dlp")  # yt-dlp loads its site extractors by name
# packages with data files or native libraries that static analysis misses (Silero VAD model, CTranslate2 DLLs, ...)
for pkg in ["faster_whisper", "ctranslate2", "onnxruntime", "webview", "tokenizers", "av", "huggingface_hub", "hf_xet",
            *(["clr_loader", "pythonnet"] if sys.platform == "win32" else [])]:
    d, b, h = collect_all(pkg)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h
ffmpeg = root / "packaging" / "ffmpeg"  # filled by build_windows.ps1; elsewhere the system ffmpeg is used
binaries += [(str(p), "ffmpeg") for p in ffmpeg.glob("ff*.exe")]

a = Analysis([str(root / "app.py")], pathex=[str(root)], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "torch", "pytest"])
pyz = PYZ(a.pure)
app = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LocalClipper", console=False, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LocalClipper-cli", console=True, upx=False)
COLLECT(app, cli, a.binaries, a.datas, name="LocalClipper", upx=False)
