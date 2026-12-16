from clipper import pick, sfx
from tests.test_core import _c, _transcript


def test_thin_keeps_effects_inside_and_apart():
    fx = [{"at": t, "name": "x"} for t in (9, 12, 14, 19, 29.9)]
    assert [e["at"] for e in sfx.thin(fx, 10, 30)] == [12, 19]  # 9 before start, 14 too close, 29.9 at the very end


def test_write_rewrites_text_and_anchors_effects_to_words(monkeypatch):
    t = _transcript()
    clips = [{**_c(10, 30, 90), "id": 1}, {**_c(40, 60, 80), "id": 2}]
    seen = {}

    def fake(prompt, model, schema, system):
        seen["prompt"], seen["schema"] = prompt, schema
        return [{"id": 1, "title": "T1", "hook": "H1", "caption": "C1", "hashtags": ["x"],
                 "sfx": [{"word": 3, "name": "vine boom"}, {"word": 4, "name": "bruh"}, {"word": 999, "name": "bruh"}]},
                {"id": 2, "title": "T2", "hook": "H2", "caption": "C2", "hashtags": ["#y"], "sfx": []}]
    monkeypatch.setattr(pick, "ask_claude", fake)
    pick.write(clips, t, "haiku", "", ["vine boom", "bruh"])
    assert [c["hook"] for c in clips] == ["H1", "H2"] and clips[0]["hashtags"] == ["#x"]
    assert clips[0]["sfx"] == [{"at": 11.9, "name": "vine boom", "vol": 0}]  # after word 3 (w23 ends 11.9); 4 too close; 999 bogus
    assert "CLIP 1 (20s):\n0:w20 1:w21" in seen["prompt"]
    assert seen["schema"]["properties"]["clips"]["items"]["properties"]["sfx"]["items"]["properties"]["name"]["enum"] == ["vine boom", "bruh"]


def test_write_without_library_asks_for_no_effects(monkeypatch):
    seen = {}
    monkeypatch.setattr(pick, "ask_claude", lambda p, m, schema, system: seen.update(s=schema) or [])
    clips = [{**_c(10, 30, 90), "id": 1}]
    pick.write(clips, _transcript(), "haiku", "", [])
    assert "sfx" not in seen["s"]["properties"]["clips"]["items"]["properties"] and clips[0]["sfx"] == [] and clips[0]["hook"] == "h"
