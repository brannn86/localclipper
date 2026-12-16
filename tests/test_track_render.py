import subprocess

from clipper import render, track


def _talk(t0, t1, a, b, fps=6):
    """samples where person at x=.3 has motion a and person at x=.7 has motion b."""
    n = int((t1 - t0) * fps)
    return [(t0 + i / fps, False, [(0.3, 0.1, a), (0.7, 0.1, b)]) for i in range(n)]


def test_framing_follows_speaker_with_hold():
    samples = _talk(0, 4, 10, 1) + _talk(4, 8, 1, 10) + _talk(8, 8.5, 10, 1)  # A, B, short A blip
    segs = track.framing(samples, 8.5)
    assert [(s["mode"], s["x"]) for s in segs] == [("face", 0.3), ("face", 0.7)]
    assert 4 <= segs[1]["start"] <= 4.5 and segs[-1]["end"] == 8.5  # blip shorter than MIN_HOLD ignored


def test_framing_cut_and_no_faces():
    samples = _talk(0, 2, 1, 1) + [(2 + i / 6, i == 0, []) for i in range(12)]
    segs = track.framing(samples, 4)
    # nobody clearly talking shows one face, not a split; no faces after the cut = wide
    assert [s["mode"] for s in segs] == ["face", "wide"] and segs[1]["start"] == 2


def test_split_only_when_both_talk():
    samples = _talk(0, 3, 20, 2) + _talk(3, 6, 20, 19) + _talk(6, 9, 2, 20)
    segs = track.framing(samples, 9)
    assert [(s["mode"], s.get("x")) for s in segs] == [("face", 0.3), ("split", 0.3), ("face", 0.7)]


def test_leftover_shots_at_edges_are_frozen_over():
    one = lambda t0, t1, x, cut=True: [(t0 + i / 6, cut and i == 0, [(x, 0.1, 1)]) for i in range(int((t1 - t0) * 6))]
    samples = one(0, 0.34, 0.2, False) + one(0.34, 9.67, 0.6) + one(9.67, 10, 0.2)
    segs = track.framing(samples, 10)
    assert len(segs) == 1 and segs[0]["x"] == 0.6
    assert segs[0]["hold_head"] == 0.34 and segs[0]["hold_tail"] == 0.33


def test_video_graph_runs_in_ffmpeg_frame_exact():
    framing = [{"start": 0, "end": 0.5, "mode": "face", "x": 0.9, "hold_head": 0.2},
               {"start": 0.5, "end": 1, "mode": "split", "x": 0.3, "x2": 0.7},
               {"start": 1, "end": 1.5, "mode": "wide"}]
    clip = {"start": 0, "end": 1.5}
    pcs = [(0.88, 1.2, "cold"), (0, 0.6, "main"), (0.88, 1.48, "main")]  # cold open, then a jump cut
    inputs, parts, snapped = render.plan(clip, pcs, framing, [{"start": 1.0, "end": 1.2}], 25)
    assert inputs == [0, 0.88] and sum(p["hi"] - p["lo"] for p in parts) == 8 + 15 + 15
    assert [x[3] for x in snapped] == [1, 0, 0]
    assert any(p["zoom"] for p in parts) and next(p for p in parts if p["inp"] == 0)["hold"] == (5, round(1.5 * 25))
    g = render.video_graph(parts, len(inputs), "25", 1920, 1080, 1080, 1920)
    ins = [x for ss in inputs for x in ("-ss", str(ss), "-f", "lavfi", "-i", "testsrc=s=1920x1080:r=25:d=1.5")]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *ins, "-filter_complex", ";".join(g),
                        "-map", "[vc]", "-f", "framecrc", "-"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert sum(1 for line in r.stdout.splitlines() if not line.startswith("#")) == 38  # exactly the planned frames


def test_framing_absorbs_flicker_at_cuts():
    one = lambda t0, t1, x, cut=True: [(t0 + i / 6, cut and i == 0, [(x, 0.1, 1)] if x else []) for i in range(int((t1 - t0) * 6))]
    samples = one(0, 0.34, None, False) + one(0.34, 10, 0.6) + one(10, 10.5, None) + one(10.5, 20, 0.4)
    segs = track.framing(samples, 20)
    assert [(s["start"], s["end"], s["mode"]) for s in segs] == [(0, 10.5, "face"), (10.5, 20, "face")]


def test_punch_in_ending_at_clip_end_leaves_no_sliver():
    clip = {"start": 0, "end": 2.0}
    framing = [{"start": 0, "end": 2.0, "mode": "face", "x": 0.5}]
    _, parts, _ = render.plan(clip, [(0, 2.0, "main")], framing, [{"start": 1.0, "end": 1.99}], 25)
    assert [(p["lo"], p["hi"], p["zoom"]) for p in parts] == [(0, 25, False), (25, 50, True)]
