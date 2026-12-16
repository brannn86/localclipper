import pytest

from clipper import edit, pick
from tests.test_core import _c, _transcript


def W(w, s, e):
    return {"w": w, "start": s, "end": e}


def test_pieces_cold_open_and_mapping():
    clip = {"start": 10, "end": 20, "cold_open": {"start": 15, "end": 17}}
    words = [W("a", 10.2, 10.5), W("b", 15.1, 15.5)]
    pcs = edit.pieces(clip, {"cold_open": True})
    assert pcs == [(15, 17, "cold"), (10, 20, "main")]
    assert edit.place(pcs, 15.2) == [pytest.approx(7.2)]                 # effects play once, in the main part
    m = edit.map_words(pcs, words)
    assert [(x["w"], round(x["start"], 2), x["brk"]) for x in m] == [("b", 0.1, False), ("a", 2.2, True), ("b", 7.1, False)]
    assert edit.pieces({**clip, "cold_open": {"start": 15, "end": 25}},
                       {"cold_open": True}) == [(10, 20, "main")]  # outside the clip: ignored


def test_options_clip_overrides_project():
    assert edit.options({}, {}) == {"cold_open": False, "zoom": True}
    assert edit.options({"cold_open": False}, {"cold_open_on": True})["cold_open"] is True
    assert edit.options({"cold_open": True, "zoom": False}, {"zoom_on": None}) == {"cold_open": True, "zoom": False}


def test_write_adds_zooms_and_cold_open(monkeypatch):
    clips = [{**_c(10, 30, 90), "id": 1}]
    monkeypatch.setattr(pick, "ask_claude", lambda p, m, schema, system: [
        {"id": 1, "title": "t", "hook": "h", "caption": "c", "hashtags": [], "zoom": [4, 5, 99],
         "cold_open": [{"from": 10, "to": 14}]}])
    pick.write(clips, _transcript(), "haiku", "", [])
    c = clips[0]
    assert c["zooms"] == [{"start": 11.95, "end": 13.4}]  # word 5 starts inside word 4's punch-in: merged away
    assert c["cold_open"] == {"start": 14.95, "end": 17.52}
