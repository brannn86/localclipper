# LocalClipper

Local podcast → short clips tool. See [PLAN.md](PLAN.md).

Status: pipeline, face tracking, UI, clip editor, sound effects, sound tags and brand kits work. Polish is next.

## Setup (each machine)

Needs: `uv`, `ffmpeg` on PATH, Node (for the UI), and Claude Code logged in (`claude` once).

```sh
uv sync                    # Mac / laptops
uv sync --extra cuda       # NVIDIA desktop (installs cuBLAS + cuDNN)
uv run python -m clipper.hw   # smoke test: shows whisper device + video encoder
```

## Pipeline (command line)

```sh
uv run python -m clipper.cli video.mp4 --clips 8 --min 30 --max 60 --lang id
uv run python -m clipper.cli "https://youtube.com/watch?v=..." --model large-v3-turbo --formats 9x16,16x9
uv run python -m clipper.cli video.mp4 --guide "funny moments only" --claude-model opus
uv run python -m clipper.cli --resume ~/LocalClipper/projects/<folder>   # continue after a crash
```

Projects live in `~/LocalClipper/projects/` (override with `LOCALCLIPPER_HOME`). Every step's
output is kept, so re-running skips finished steps. Delete `clips.json` to re-pick, or a file in
`out/` to re-render it.

Sound effects: put audio files in `~/LocalClipper/sfx/` named after what they sound like
(`vine boom.mp3`, `crowd laugh.wav`; subfolders are fine). Claude places them where they fit; the
editor's Sound tab adjusts them. Untick "Add sound effects" on the new-project screen to skip.

Settings shows startup checks (ffmpeg, Claude login, Whisper model, yt-dlp age, disk space), lets you
download Whisper models ahead of time, and has an **Update yt-dlp** button for when YouTube downloads
start failing. Time estimates learn this machine's speed: the second job's ETA is close.

Every clip: key words get a punch-in zoom and the audio is levelled to -14 LUFS. A cold open (the
clip's best line first) is optional. Switch these on the new-project screen, per clip in the
editor's Cuts tab, or with `--no-zoom`, `--cold-open`.

Brand kits: make them on the Brand kits screen (logo, font file, colors, vertical intro/outro,
background music). They live in `~/LocalClipper/kits/<id>/`; use one from the CLI with `--kit <id>`.

## Desktop app

```sh
cd ui && npm install && npm run build && cd ..
uv run app.py          # desktop window
cd ui && npm run dev   # browser with hot reload
```

## Tests

```sh
uv run pytest -q
```

## Windows app

On a Windows PC, in PowerShell from the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script installs everything it needs (uv, Python 3.12 and all Python packages, Node.js via winget,
ffmpeg) and produces `dist\LocalClipper\LocalClipper.exe` plus `dist\LocalClipper-windows.zip`.
Copy the zip to any Windows 10/11 PC, unzip, run `LocalClipper.exe`. The PC needs the Microsoft Edge WebView2 Runtime (built into Windows 11 and most updated Windows 10; the app links to the installer if it is missing). Or build it on GitHub:
Actions → "Windows build" → Run workflow, then download the zip from the run.

What the app fetches by itself on first use: Whisper/face/sound models, CUDA libraries on NVIDIA PCs
(~1.3 GB, transcription on the GPU), and Claude Code (Settings → Install opens a terminal with the
official installer, then you log in there). ffmpeg is inside the zip.
`LocalClipper-cli.exe --cli video.mp4 ...` runs the pipeline in a console.
