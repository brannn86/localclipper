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
    assert [s["mode"] for s in segs] == ["split", "wide"] and segs[1]["start"] == 2


def test_graph_runs_in_ffmpeg():
    framing = [{"start": 0, "end": 0.5, "mode": "face", "x": 0.9},
               {"start": 0.5, "end": 1, "mode": "split", "x": 0.3, "x2": 0.7},
               {"start": 1, "end": 1.5, "mode": "wide"}]
    g = render.build_graph(framing, 1920, 1080, 1080, 1920, "")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=1920x1080:d=1.5",
                        "-filter_complex", g, "-map", "[vout]", "-f", "null", "-"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_framing_absorbs_flicker_at_cuts():
    one = lambda t0, t1, x, cut=True: [(t0 + i / 6, cut and i == 0, [(x, 0.1, 1)] if x else []) for i in range(int((t1 - t0) * 6))]
    samples = one(0, 0.34, None, False) + one(0.34, 10, 0.6) + one(10, 10.5, None) + one(10.5, 20, 0.4)
    segs = track.framing(samples, 20)
    assert [(s["start"], s["end"], s["mode"]) for s in segs] == [(0, 10.5, "face"), (10.5, 20, "face")]
