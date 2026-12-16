import numpy as np

from clipper import pick, tags


def test_mel_matrix_matches_tf_shape_and_band_edges():
    m = tags._mel_matrix()
    assert m.shape == (257, 64) and not m[0].any()       # DC bin zeroed like tf.signal
    hz = np.linspace(0, 8000, 257)
    used = hz[m.any(axis=1)]
    assert 125 < used.min() < 160 and 7300 < used.max() < 7500  # 125-7500 Hz band


def test_detect_merges_and_drops_short(monkeypatch):
    t = np.arange(20) * 0.48
    laugh = np.zeros(20); laugh[[2, 3, 4, 10]] = 0.5      # one 3-patch laugh, one single patch
    music = np.zeros(20); music[15] = 0.9                  # 0.96 s of music: below the 3 s minimum
    monkeypatch.setattr(tags, "scores", lambda a, f=None: (t, {"laughter": laugh, "applause": np.zeros(20), "music": music}))
    out = tags.detect(None)
    assert [(o["tag"], o["start"], o["end"]) for o in out] == [("laughter", 0.96, 2.88), ("laughter", 4.8, 5.76)]
    assert all(type(o["end"]) is float for o in out)


def test_claude_sees_tags_in_transcript_and_clip_words(monkeypatch):
    words = [{"w": f"w{i}", "start": i, "end": i + 0.5} for i in range(10)]
    t = {"lang": "id", "duration": 10, "segments": [{"start": 0, "end": 10, "text": "hi", "words": words}],
         "tags": [{"tag": "laughter", "start": 4.2, "end": 5.5}]}
    assert pick.transcript_text(t) == "[0.0-10.0] hi\n[4.2-5.5] (laughter)"
    seen = {}
    monkeypatch.setattr(pick, "ask_claude", lambda p, m, schema, system: seen.update(p=p) or [])
    pick.write([{"id": 1, "start": 2, "end": 8, "hook": "h"}], t, "haiku", "", [])
    assert "0:w2 1:w3 2:w4 (laughter) 3:w5" in seen["p"]
