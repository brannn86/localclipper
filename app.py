"""LocalClipper desktop app: pywebview window + Python API for the Svelte UI."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import bottle
import webview

from clipper import checks, edit, hw, kits, media, models, pick, pipeline, sfx

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))  # PyInstaller build: files sit in _MEIPASS
DIST = HERE / "ui" / "dist" / "index.html"
PROJECTS = pipeline.ROOT / "projects"


class Cancelled(Exception):
    pass


def project_dir(pid):
    d = PROJECTS / pid
    if d.parent != PROJECTS or not (d / "project.json").is_file():  # pid comes from JS: no path tricks
        raise ValueError(f"No such project: {pid}")
    return d


def outputs(d):
    """Finished clip files (in-progress renders are *.part.mp4)."""
    return sorted(f.name for f in (d / "out").glob("clip*.mp4") if not f.name.endswith(".part.mp4"))


def start_media_server():
    """Serves project files to <video> with Range support (bottle.static_file), localhost only."""
    app = bottle.Bottle()
    app.route("/media/<path:path>", callback=lambda path: bottle.static_file(path, root=str(PROJECTS)))
    app.route("/sfx/<path:path>", callback=lambda path: bottle.static_file(path, root=str(sfx.folder())))
    app.route("/kits/<path:path>", callback=lambda path: bottle.static_file(path, root=str(kits.folder())))

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class Quiet(WSGIRequestHandler):
        def log_message(self, *a):
            pass

    srv = make_server("127.0.0.1", 0, app, server_class=Server, handler_class=Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}/media"


class Api:
    def __init__(self, media_url):
        self._media = media_url
        self._window = None
        self._job = None  # pid of the running job
        self._cancel = False
        self._last_push = 0
        self._dl = {}  # whisper model download started from Settings: {model, frac, error, done}

    # --- info ---------------------------------------------------------------
    def info(self):
        s = hw.summary()
        return {**s, "claude": bool(shutil.which("claude")), "ffmpeg": bool(shutil.which("ffmpeg")),
                "media": self._media, "projects_dir": str(PROJECTS), "running": self._job}

    def checks(self):
        return checks.run(pipeline.DEFAULTS["model"], pipeline.ROOT)

    def claude_terminal(self, install):
        checks.claude_terminal(bool(install))

    def update_ytdlp(self):
        if self._job:
            raise RuntimeError("Wait until the running project finishes")
        new, updated = media.update_ytdlp()
        return {"version": new, "updated": updated}

    def whisper_models(self):
        return {"models": {m: models.whisper_ready(m) for m in pipeline.WHISPER_MB}, "download": self._dl}

    def download_model(self, model):
        if model not in pipeline.WHISPER_MB:
            raise ValueError(f"Unknown model: {model}")
        if self._dl and not self._dl.get("done") and not self._dl.get("error"):
            raise RuntimeError("A model is already downloading")
        self._dl = {"model": model, "frac": 0, "error": None, "done": False}

        def work():
            try:
                models.whisper_download(model, lambda f: self._dl.update(frac=f))
                self._dl["done"] = True
            except Exception as e:
                self._dl["error"] = str(e)

        threading.Thread(target=work, daemon=True).start()

    def sfx_library(self):
        """Effect names plus the URL to preview them; the editor appends the file's path."""
        d = sfx.folder()
        return {"folder": str(d), "url": self._media.rsplit("/media", 1)[0] + "/sfx",
                "files": {n: p.relative_to(d).as_posix() for n, p in sfx.library().items()}}

    # --- brand kits ---------------------------------------------------------
    def kits_list(self):
        """Kits plus `files_url`: kit files are at {files_url}/{kit id}/{file name} for previews."""
        return {"kits": kits.list_kits(), "files_url": self._media.rsplit("/media", 1)[0] + "/kits"}

    def kit_save(self, kit):
        return kits.save(kit)

    def kit_delete(self, kid):
        kits.delete(kid)

    def kit_choose_file(self, kid, slot):
        """Opens a file dialog for one slot (logo, font_file, intro, outro, music); None if cancelled."""
        exts = ";".join(f"*{e}" for e in sorted(kits.SLOTS[slot]))
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(f"{slot} ({exts})",))
        return kits.set_file(kid, slot, r[0]) if r else None

    def kit_clear_file(self, kid, slot):
        return kits.clear_file(kid, slot)

    def choose_video(self):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(
            "Video files (*.mp4;*.mov;*.mkv;*.webm;*.m4v)", "All files (*.*)"))
        return r[0] if r else None

    # --- projects -----------------------------------------------------------
    def list_projects(self):
        out = []
        for d in sorted(PROJECTS.glob("*/project.json"), reverse=True):
            d = d.parent
            p = pipeline.read_json(d / "project.json")
            clips = pipeline.read_json(d / "clips.json") if (d / "clips.json").exists() else []
            rendered = len(outputs(d))
            status = "Running" if self._job == d.name else "Rendered" if rendered else "Ready" if clips else "Incomplete"
            out.append({"id": d.name, "title": p.get("title"), "source": p["source"], "duration": p.get("duration"),
                        "clips": len(clips), "rendered": rendered, "status": status, "settings": p["settings"]})
        return out

    def create_project(self, source, settings):
        if settings.get("claude_model", "sonnet") not in pick.MODELS:
            raise ValueError(f"Unknown Claude model: {settings['claude_model']}")
        if settings.get("kit"):
            kits.kit_dir(settings["kit"])  # raises for a kit that doesn't exist
        d = pipeline.new_project(source, **settings)
        self.start(d.name)
        return d.name

    def project(self, pid):
        d = project_dir(pid)
        r = {"id": pid, "project": pipeline.read_json(d / "project.json"), "media": f"{self._media}/{pid}"}
        for k in ("clips", "transcript", "tags"):
            r[k] = pipeline.read_json(d / f"{k}.json") if (d / f"{k}.json").exists() else None
        r["source_file"] = next((f.name for f in d.glob("source.*")), None)
        r["outputs"] = outputs(d)
        return r

    def clip_plan(self, pid, clip):
        """What a clip will play with its current (maybe unsaved) edits: cold open + clip, and lengths."""
        d = project_dir(pid)
        st = pipeline.read_json(d / "project.json")["settings"]
        opts = edit.options(st, clip)
        pcs = edit.pieces(clip, opts)
        return {"options": opts, "pieces": pcs, "duration": round(sum(b - a for a, b, _ in pcs), 2),
                "original": round(clip["end"] - clip["start"], 2)}

    def save_clip(self, pid, clip):
        """Replaces one clip by id and deletes its rendered files so the next render redoes them."""
        d = project_dir(pid)
        clips = pipeline.read_json(d / "clips.json")
        clips = [clip if c["id"] == clip["id"] else c for c in clips]
        pipeline.write_json(d / "clips.json", clips)
        for f in (d / "out").glob(f"clip{clip['id']:02d}_*"):
            f.unlink()

    def set_selected(self, pid, ids):
        d = project_dir(pid)
        clips = pipeline.read_json(d / "clips.json")
        for c in clips:
            c["selected"] = c["id"] in ids
        pipeline.write_json(d / "clips.json", clips)

    def open_folder(self, pid):
        d = project_dir(pid) / "out"
        d.mkdir(exist_ok=True)
        if sys.platform == "win32":
            os.startfile(d)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(d)])

    # --- Claude instructions ------------------------------------------------
    def presets(self):
        """[{name, text, builtin}] — built-ins first, then the user's own."""
        user = {k: v for k, v in pipeline.presets().items() if pick.PRESETS.get(k) != v}
        return ([{"name": k, "text": v, "builtin": True} for k, v in pick.PRESETS.items() if k not in user] +
                [{"name": k, "text": v, "builtin": False} for k, v in user.items()])

    def save_preset(self, name, text):
        name = name.strip()
        if not name or not text.strip():
            raise ValueError("A preset needs a name and some instructions")
        f = pipeline.ROOT / "presets.json"
        user = pipeline.read_json(f) if f.exists() else {}
        user[name] = text.strip()
        pipeline.save_presets(user)

    def delete_preset(self, name):
        f = pipeline.ROOT / "presets.json"
        user = pipeline.read_json(f) if f.exists() else {}
        user.pop(name, None)  # built-ins can't be deleted; deleting an edited built-in restores the original
        pipeline.save_presets(user)

    def claude_models(self):
        return pick.MODELS

    def repick(self, pid, guide, claude_model):
        """New instructions → ask Claude again. Keeps download + transcript; drops clips, edits, renders, previews."""
        d = project_dir(pid)
        if self._job:
            raise RuntimeError("Another project is still processing")
        if claude_model not in pick.MODELS:
            raise ValueError(f"Unknown Claude model: {claude_model}")
        proj = pipeline.read_json(d / "project.json")
        proj["settings"].update(guide=guide, claude_model=claude_model)
        pipeline.write_json(d / "project.json", proj)
        for f in [d / "clips.json", *(d / "out").glob("clip*"), *(d / "preview").glob("clip*")]:
            f.unlink(missing_ok=True)
        self.start(pid)

    # --- jobs ---------------------------------------------------------------
    def start(self, pid):
        """Runs (or resumes) the pipeline in the background. Progress arrives via window.__progress(u)."""
        d = project_dir(pid)
        if self._job:
            raise RuntimeError("Another project is still processing")
        self._job, self._cancel = pid, False

        def work():
            try:
                pipeline.run(d, lambda u: self._push(pid, u))
                self._send(pid, {"done": True})
            except Cancelled:
                self._send(pid, {"cancelled": True})
            except Exception as e:
                self._send(pid, {"error": str(e)})
            finally:
                self._job = None

        threading.Thread(target=work, daemon=True).start()

    def cancel(self):
        self._cancel = True

    def _push(self, pid, u):
        if self._cancel:
            raise Cancelled()
        now = time.monotonic()
        if now - self._last_push > 0.2 or u["step_pct"] in (0, 100, None):  # max ~5 updates/s to the UI
            self._last_push = now
            self._send(pid, u)

    def _send(self, pid, u):
        if self._window:
            self._window.evaluate_js(f"window.__progress && window.__progress({json.dumps({**u, 'pid': pid})})")


def setup_env():
    """Bundled ffmpeg and the Claude Code native install dir on PATH; no console windows from a windowed build."""
    extra = [HERE / "ffmpeg", Path.home() / ".local" / "bin"]
    os.environ["PATH"] = os.pathsep.join([str(p) for p in extra if p.is_dir()] + [os.environ.get("PATH", "")])
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        class NoWindow(subprocess.Popen):  # ffmpeg/claude would each flash a console window otherwise
            def __init__(self, *a, **k):
                k.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
                super().__init__(*a, **k)
        subprocess.Popen = NoWindow


def main():
    setup_env()
    if sys.argv[1:2] == ["--cli"]:  # LocalClipper.exe --cli video.mp4 ...: the pipeline without the window
        sys.argv.pop(1)
        from clipper import cli
        return cli.main()
    if not DIST.exists():
        sys.exit("UI not built. Run: cd ui && npm install && npm run build")
    if sys.platform == "win32":
        from webview.platforms import winforms  # picks Edge WebView2 if installed, else falls back to IE
        if winforms.renderer == "mshtml":  # IE can't run the UI: it would just show a white window
            import ctypes, webbrowser
            ctypes.windll.user32.MessageBoxW(None, "LocalClipper needs the Microsoft Edge WebView2 Runtime.\n\n"
                                             "Click OK to open the download page, install the Evergreen Runtime, "
                                             "then start LocalClipper again.", "LocalClipper", 0x10)
            webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/#download")
            sys.exit(1)
    PROJECTS.mkdir(parents=True, exist_ok=True)
    api = Api(start_media_server())
    api._window = webview.create_window("LocalClipper", str(DIST), js_api=api, width=1400, height=900, min_size=(1100, 700))
    webview.start(http_server=True, gui="qt" if sys.platform == "linux" else None)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
