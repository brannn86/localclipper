import json
from clipper import pick, subs
from clipper.progress import Progress


def _transcript(n=200, step=0.5):
    words = [{"w": f"w{i}", "start": i * step, "end": i * step + 0.4, "p": 1} for i in range(n)]
    return {"lang": "id", "duration": n * step, "segments": [{"start": 0, "end": n * step, "text": "", "words": words}]}


def _c(start, end, score):
    return {"start": start, "end": end, "score": score, "reason": "", "title": "t", "hook": "h", "caption": "", "hashtags": ["a"]}


def test_clean_snaps_clamps_and_drops_overlaps():
    t = _transcript()
    raw = [_c(10.1, 30.2, 90), _c(20, 40, 80), _c(50, 95, 70), _c(60, 61, 99)]
    out = pick.clean(raw, t, n=5, min_len=15, max_len=30)
    assert [c["score"] for c in out] == [90, 70]  # 99 too short, 80 overlaps 90
    a, b = out
    assert a["start"] == 9.85 and a["id"] == 1 and a["hashtags"] == ["#a"]
    assert b["end"] - b["start"] <= 30 + 0.5  # clamped to max_len (+ breathing room)


def test_lines_break_on_count_pause_and_sentence_end():
    w = lambda s, t, e: {"w": s, "start": t, "end": e}
    words = [w("a", 0, .2), w("b.", .3, .5), w("c", .6, .8), w("d", 2.0, 2.2), w("e", 2.3, 2.5), w("f", 2.6, 2.8)]
    assert [[x["w"] for x in l] for l in subs.lines(words, 2)] == [["a", "b."], ["c"], ["d", "e"], ["f"]]


def test_ass_highlights_each_word_once():
    t = _transcript(20)
    ass = subs.build_ass({"start": 1.0, "end": 6.0, "hook": "Hi {x}"}, t, 1080, 1920)
    dialogue = [l for l in ass.splitlines() if l.startswith("Dialogue: 0")]
    assert len(dialogue) == 10 and all(l.count("\\fscx108") == 1 for l in dialogue)
    assert "Hi (x)" in ass and "0:00:00.00" in dialogue[0]


def test_progress_learns_speed_and_eta(tmp_path):
    t = [0.0]
    seen, f = [], tmp_path / "speeds.json"
    p = Progress(["transcribe", "render"], seen.append, f, clock=lambda: t[0])
    p.size("transcribe", 100, "transcribe:tiny:cpu")
    p.size("render", 10)
    p.update("transcribe", 0, "x")
    assert seen[-1]["eta"] == 100 * 0.3 + 10 * 1.0  # first run: guesses
    t[0] = 20
    p.update("transcribe", 0.5, "x")  # half done in 20 s: blends towards 20 s left
    assert 15 < seen[-1]["eta"] - 10 < 20
    t[0] = 40
    p.update("render", 0, "y")  # transcribe finished in 40 s → 0.4 s per unit learned
    assert json.loads(f.read_text()) == {"transcribe:tiny:cpu": 0.4}
    t[0] = 45
    p.update("render", 1, "Done")
    assert seen[-1]["pct"] == 100 and seen[-1]["eta"] == 0
    p2 = Progress(["transcribe"], seen.append, f, clock=lambda: t[0])
    p2.size("transcribe", 50, "transcribe:tiny:cpu")
    p2.update("transcribe", 0, "x")
    assert seen[-1]["eta"] == 20  # next run uses the learned speed


def test_progress_pct_never_goes_back_and_ignores_skipped():
    seen = []
    p = Progress(["preview", "render"], seen.append, clock=lambda: 5.0)
    p.update("preview", 1, "x")
    first = seen[-1]["pct"]
    p.size("render", 1000)  # estimate revised upwards
    p.update("render", 0, "y")
    assert seen[-1]["pct"] >= first
    p.skip("render")
    p.update("render", 1, "Done")  # skipped/unknown steps are ignored, not a crash
    assert seen[-1]["pct"] == 100


def test_ass_applies_word_edits():
    t = _transcript(20)
    clip = {"start": 1.0, "end": 3.0, "word_edits": {"1.00": {"w": "HELLO"}, "1.50": {"w": ""}}}
    ass = subs.build_ass(clip, t, 1080, 1920)
    assert "HELLO" in ass and "W3" not in ass and "W4" in ass


def test_ass_lines_never_overlap():
    t = _transcript(40, step=0.3)  # tight speech: linger would collide with next line
    ass = subs.build_ass({"start": 0, "end": 12}, t, 1080, 1920)
    ev = [l.split(",")[1:3] for l in ass.splitlines() if l.startswith("Dialogue: 0")]
    secs = lambda s: sum(float(x) * m for x, m in zip(s.split(":"), (3600, 60, 1)))
    assert all(secs(ev[i][1]) <= secs(ev[i + 1][0]) + 1e-6 for i in range(len(ev) - 1))


def test_clean_ends_on_sentence_not_mid_sentence():
    t = _transcript()
    ws = t["segments"][0]["words"]
    ws[55]["w"] = "end."   # sentence end at 27.9s
    ws[85]["w"] = "late."  # sentence end at 42.9s: too long for max 30
    out = pick.clean([_c(10, 40, 90)], t, n=1, min_len=15, max_len=30)
    assert out[0]["end"] == 27.95  # last word "end." + gap up to the next word, not the max_len clamp mid-sentence


def test_hook_shows_briefly_then_fades():
    t = _transcript()
    clip = {"start": 0, "end": 30, "hook": "one two three four five six"}
    assert subs.hook_dur(clip) == 2.8 and subs.hook_dur({**clip, "hook_dur": 1}) == 1
    ass = subs.build_ass(clip, t, 1080, 1920, subs.DEFAULT_STYLE, "none")
    assert "Dialogue: 1,0:00:00.00,0:00:02.80,Hook,,0,0,0,,{\\fad(0,300)}one two" in ass


def test_whisper_download_reports_bytes(monkeypatch):
    import huggingface_hub
    from clipper import models

    def fake(repo, allow_patterns=None, tqdm_class=None):
        bar = tqdm_class(total=200, unit="B")  # how huggingface_hub reports bytes
        bar.update(50)
        bar.update(150)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake)
    seen = []
    models.whisper_download("tiny", seen.append, force_cpu=True)
    assert seen == [0.25, 1.0]


def test_subtitle_size_and_height_ignore_safe_zone():
    t = {"segments": [{"words": [{"w": "hi", "start": 0.0, "end": 0.5}]}]}
    ass = subs.build_ass({"start": 0, "end": 1}, t, 1080, 1920, {"sub_y": 0.95, "sub_size": 2})
    assert "Style: Sub,Montserrat ExtraBold,162," in ass and ",0,2,54,54,96,1" in ass  # 5% of 1920 from the bottom
