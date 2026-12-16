# LocalClipper — Plan

A personal desktop app that turns long videos (mostly multi-person podcasts) into
branded short-form clips (9:16) and landscape clips (16:9), fully local except for
moment-picking via the user's own Claude Pro login (`claude -p`, no API key).

Single user, three machines:

| Machine | Transcribe | Encode |
|---|---|---|
| Desktop, RTX 5060 (Blackwell) | faster-whisper, CUDA | NVENC |
| ThinkPad i7, iGPU | faster-whisper, CPU int8 | QuickSync / VAAPI |
| MacBook, Apple Silicon | mlx-whisper (Metal) | VideoToolbox |

Fallback encoder everywhere: libx264.

---

## 1. Stack

| Layer | Choice | Notes |
|---|---|---|
| Window | **pywebview** | Native webview on Win/Linux/Mac. No installers/signing: personal use, run with `uv run`. |
| UI | **Svelte 5 + Vite** (`ui/`) | Built to `ui/dist`, loaded by pywebview. Dev: `npm run dev` in a browser. |
| Backend | **Python 3.12**, managed by `uv` | Exposed to the UI via pywebview `js_api`; progress pushed back with `evaluate_js`. |
| Media serving | bottle (ships with pywebview) | Local HTTP with Range support so `<video>` can seek project files. |
| Download | **yt-dlp** (pip package, updatable from Settings) | |
| Transcribe | **faster-whisper** / **mlx-whisper** (Mac only, platform marker) | Same `transcript.json` output. Silero VAD before mlx to match faster-whisper's `vad_filter`. |
| Moments | **`claude -p`** headless | No tools, temp cwd, JSON only, validate + 1 retry. |
| Faces | **OpenCV YuNet** (+ landmarks for mouth) | Runs only on picked clip ranges. |
| Render | **ffmpeg** (system binary, checked on startup) | ASS karaoke subs via libass, overlays, intro/outro concat. |

First thing to verify before any feature work: **CTranslate2 (faster-whisper) on RTX 5060 / CUDA 12.8+**.
Fallback for that machine only: whisper.cpp CUDA build behind the same `transcribe()` interface.

---

## 2. User flow (screens)

1. **Home** — drop a video / paste a YouTube link, list of recent projects.
2. **New project setup** — brand kit, whisper model, language (id / su / en / auto),
   number of clips, clip length range, outputs (9:16, 16:9), target platform safe zone.
3. **Processing** — overall progress bar (%, ETA, current task name), per-step list.
4. **Review** — grid of picked clips: thumbnail, score, duration, title, hashtags,
   select/deselect, "Render selected".
5. **Clip editor** — live preview (HTML video + subtitle/safe-zone overlay, no render),
   trim in/out, word-level subtitle text & timing edit, framing timeline
   (auto / speaker A / B / split / wide), title/caption/hashtags, re-render this clip.
5b. **Claude instructions** ✅ — optional instructions box + presets (built-in and your own, in
   `~/LocalClipper/presets.json`), Claude model dropdown (sonnet default / opus / haiku), and
   "Re-pick with Claude" on the Review screen (keeps transcript, replaces clips/edits/renders).
6. **Brand kits** — list + kit editor (logo top-left/right, font, colors, intro/outro for
   vertical clips, optional background music).
7. **Settings** — hardware detected (GPU, encoder), whisper model downloads,
   Claude login status, yt-dlp update, output folder.

---

## 3. Pipeline

```
download → extract audio → transcribe → pick moments → track faces → build subs → render
  yt-dlp     ffmpeg 16k wav  whisper     claude -p      opencv        .ass         ffmpeg
```

Each step writes its output into the project folder and is skipped if the output exists
(resume after crash, re-render without re-transcribing).

### Progress & ETA
- Step weights (default): download 10, transcribe 45, pick 5, track 10, render 30.
- Real progress from: yt-dlp `--newline`, faster-whisper segment end / duration,
  ffmpeg `-progress pipe:1` (`out_time_us`), face tracking frame count.
- `claude -p`: indeterminate (spinner + elapsed), ETA from past runs.
- ETA learns per machine: store seconds-per-media-second per step+model in
  `~/.localclipper/stats.json`.
- Label format: `Transcribing (large-v3-turbo) · 43% · ~2m 10s left`.

### Moment picking (Claude)
- Input: transcript as `[mm:ss] SPEAKER?: text` lines + sound tags if any.
- Ask for N clips within [min, max] seconds, each with: `start`, `end`, `score`,
  `reason`, `title`, `caption`, `hashtags[]`, `hook` — in the clip's language.
- Snap returned times to word boundaries; clamp length; drop overlaps.
- Pro usage limits: one call per video; surface "limit reached, resets at …" errors clearly.

### Face tracking (vertical only)
1. Shot cuts: ffmpeg `scdet`.
2. Per shot, YuNet faces at ~5 fps.
3. 1 face → follow it. 2+ faces → active speaker = mouth-open variance correlated
   with audio RMS. Unsure → split layout (two faces stacked).
4. Smooth crop center: dead-zone + easing, no move inside a shot unless the face leaves.
5. Result: framing segments `[{start, end, mode, cx, cy}]`, editable in the clip editor.

### Subtitles
- Word timestamps from whisper → ASS with per-word highlight (`\k` karaoke or per-word events).
- Style from brand kit (font, size, colors, outline, position inside safe zone).
- Max N words per line, break on pauses.

### Render
- Encoder auto-detect at startup (`ffmpeg -encoders` + a 1-frame test encode).
- Graph: crop/scale per framing segment → overlays (logo, assets) → ASS burn-in →
  concat intro/outro → encode.
- Hardware encoder if it passes the test, else libx264.

---

## 4. Data on disk

```
~/LocalClipper/
  projects/<slug>/
    project.json      # source, settings, step status
    source.mp4
    audio.wav
    transcript.json   # {lang, duration, segments:[{start,end,text,words:[{w,start,end,p}]}], tags:[]}
    clips.json        # [{id,start,end,score,title,caption,hashtags,framing:[],sub_edits:{}}]
    faces/<clip>.json
    out/<clip>_9x16.mp4, <clip>_16x9.mp4
  kits/<name>/
    kit.json          # logo, position, fonts, colors, subtitle style, intro, outro, assets, safe zones
    assets…
```

Project folders are self-contained: transcribe on the desktop, edit on the laptop.

Safe zone presets (fraction of frame, editable per kit):

| Platform | top | bottom | left | right |
|---|---|---|---|---|
| TikTok | 0.10 | 0.20 | 0.05 | 0.12 |
| Reels | 0.12 | 0.20 | 0.05 | 0.10 |
| Shorts | 0.10 | 0.18 | 0.05 | 0.12 |

(Starting values; tune against real screenshots.)

---

## 5. Code layout (target)

```
app.py                # pywebview window + Api class
clipper/
  project.py          # folder + json read/write, step status
  hw.py               # GPU / encoder / platform detection
  download.py         # yt-dlp
  transcribe.py       # faster-whisper | mlx-whisper → transcript.json
  pick.py             # claude -p prompt + validation
  track.py            # scdet + YuNet + speaker heuristic + smoothing
  subs.py             # ASS karaoke generation
  render.py           # ffmpeg graph + progress parsing
  progress.py         # weights, ETA, stats.json
ui/                   # Svelte app
```

---

## 6. Milestones

0. **UI mockup** ✅
1. **Smoke tests per machine** — `uv run python -m clipper.hw`. ✅ ThinkPad-class Linux laptop (CPU + VAAPI).
   ⏳ RTX 5060 desktop (CUDA/NVENC), ⏳ MacBook (mlx/VideoToolbox).
2. **CLI pipeline** ✅ — `python -m clipper.cli`: download/copy → audio → transcribe → Claude → render, resumable.
3. **Face tracking** ✅ — YuNet faces, histogram cut detection, mouth-motion speaker pick with 1.5 s hold,
   static framing segments (face / split / wide-blur). Verified on single-person and multicam podcast footage.
   ⏳ Not yet verified: two people in one wide shot (active-speaker heuristic).
4. **Wire UI** ✅ — new project, live progress (%, ETA, task), review grid, cancel/resume.
5. **Clip editor** ✅ — canvas preview with the render's crop math, trim, word text/timing edits,
   framing override per segment, title/hook/caption/hashtags, save & re-render.
5b. **Claude instructions** ✅ — optional instructions box + presets (built-in and your own, in
   `~/LocalClipper/presets.json`), Claude model dropdown (sonnet default / opus / haiku), and
   "Re-pick with Claude" on the Review screen (keeps transcript, replaces clips/edits/renders).
5c. **Clip finishing** ✅ — clips end on sentence ends with audio fades; hook shows ~2 s then fades.
   Second Claude pass ("write") rewrites title/hook/caption/hashtags from each final clip's own words
   and places sound effects from `~/LocalClipper/sfx/` (file name = description, ≥6 s apart,
   levelled 3 dB under the voice). Editor Sound tab: move, swap, volume, add, remove.
5d. **Sound tags** ✅ — YAMNet (Qualcomm AI Hub ONNX export, 15 MB, downloaded on first use to
   `~/LocalClipper/models/yamnet`) on onnxruntime CPU: laughter / applause / music → `tags.json`
   (~30 s per 45 min of audio on the laptop). Shown to Claude in the transcript and per-clip words,
   and as 😂 👏 🎵 markers on the editor timeline. Laughter threshold 0.15, tuned on one podcast.
6. **Brand kits** ✅ — `~/LocalClipper/kits/<id>/kit.json` + copies of its files. Logo top-left/right
   inside the safe zone (size, opacity); subtitle font file (name read from the font, loaded via
   libass fontsdir) and colors; intro/outro on 9:16 only, 0.3 s crossfade, any size fitted to
   1080x1920; optional background music looped 18 dB under the voice. Editor Style tab switches parts
   off per clip and overrides the highlight color. No ducking yet.
6b. **Better clips** ✅ — frame-exact render plan (`edit.pieces` → `render.plan`): optional cold open
   (Claude's best 1-5 s line first),
   punch-in zooms on 1-2 key words (Claude), loudness to -14 LUFS with a -1 dBTP limiter.
   Tracking checks every frame for camera cuts; a leftover shot (< 1 s) at a clip's start/end is
   covered by freezing the real shot's first/last frame (audio untouched). Speaker framing switches
   after 0.8 s; split screen only when both people talk. Editor Cuts tab. Silence/filler removal was
   tried and dropped: it made clips look and sound choppy.
7. **Polish** ✅ — startup checks (`clipper/checks.py`: ffmpeg, Claude Code login, Whisper model, yt-dlp
   age, disk space) on Home and Settings; first-run "models" step with byte progress (Whisper via
   huggingface_hub's tqdm hook, YAMNet/YuNet via `models.fetch`), Download buttons in Settings;
   yt-dlp update button (newest wheel from PyPI, sha256-checked, into `~/LocalClipper/yt-dlp`, used when
   newer than the bundled one); ETA from learned seconds-per-unit per step (`~/LocalClipper/speeds.json`,
   keyed by Whisper model + device and render mode), blended with the running step's own speed.

8. **Windows package** ✅ — `packaging/build_windows.ps1` (+ GitHub Actions `windows.yml`): PyInstaller
   onedir with ffmpeg (BtbN, sha256-checked); runtime downloads CUDA wheels from PyPI into
   `~/LocalClipper/cuda` on NVIDIA PCs, one-click Claude Code install/login terminal. Spec verified by a
   Linux build (full pipeline with `--cli`); the Windows build itself is untested here.

### Decisions made while building
- `claude -p` runs with `--system-prompt`, `--tools ""`, `--setting-sources ""`, empty MCP config and
  `--json-schema`: ~1k tokens overhead instead of ~68k, answer arrives as `structured_output`.
- Whisper audio is read from our own 16 kHz WAV (faster-whisper's PyAV loader breaks with new PyAV).
- Cut detection uses HSV-histogram jumps on the analysis frames instead of a separate `scdet` pass.
- Framing is static per segment (hard cut on speaker change), no camera easing.
- **Linux only:** the pip Qt WebEngine can't play H.264, so the pipeline makes VP9 previews of each clip
  ±20 s (`preview/clipNN.webm`, ~4× realtime on the laptop). The editor plays those; trims stay inside that range.
- Word edits are stored per clip as `word_edits`, keyed by the word's original start time, so they survive trims.

## 7. Known risks

- Active speaker detection in wide shots will be wrong sometimes → manual framing override is required, not optional.
- Sundanese transcription quality is weak → subtitle editing is essential.
- Whisper sound tags are unreliable → out of scope for v1 (possible later: YAMNet audio events).
- Claude Pro usage limits; `claude -p` flags can change between versions → pin behaviour in one module (`pick.py`).
- RTX 5060 support in CTranslate2 unverified.

## 8. Not in v1

Speaker diarization (pyannote), sound-event detection, auto-posting to platforms,
installers/code signing, multi-user.
