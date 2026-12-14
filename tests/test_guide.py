import pytest

import app
from clipper import pick, pipeline


def _t():
    return {"lang": "id", "duration": 10, "segments": [{"start": 0, "end": 5, "text": "halo semua", "words": []}]}


def test_prompt_includes_instructions_only_when_given():
    assert "EDITOR INSTRUCTIONS" not in pick.build_prompt(_t(), 3, 20, 40, "  ")
    p = pick.build_prompt(_t(), 3, 20, 40, "funny moments only")
    assert "EDITOR INSTRUCTIONS" in p and "funny moments only" in p
    assert p.index("funny moments only") < p.index("TRANSCRIPT")  # guidance before the transcript


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    monkeypatch.setattr(app, "PROJECTS", tmp_path / "projects")
    return tmp_path


def test_presets_save_override_delete(home):
    api = app.Api("")
    builtin = {p["name"] for p in api.presets() if p["builtin"]}
    assert builtin == set(pick.PRESETS)
    api.save_preset("Mine", "only the guest")
    api.save_preset("Funny", "my own funny")  # overrides a built-in
    by = {p["name"]: p for p in api.presets()}
    assert by["Mine"]["text"] == "only the guest" and not by["Funny"]["builtin"] and by["Funny"]["text"] == "my own funny"
    api.delete_preset("Funny")  # restores the built-in
    by = {p["name"]: p for p in api.presets()}
    assert by["Funny"]["builtin"] and by["Funny"]["text"] == pick.PRESETS["Funny"]
    with pytest.raises(ValueError):
        api.save_preset(" ", "x")


def test_repick_keeps_transcript_drops_clips(home, monkeypatch):
    src = home / "v.mp4"
    src.write_bytes(b"x")
    d = pipeline.new_project(str(src))
    for f in ("transcript.json", "clips.json"):
        (d / f).write_text("[]")
    (d / "out").mkdir()
    (d / "out" / "clip01_9x16.mp4").write_bytes(b"x")
    started = []
    api = app.Api("")
    monkeypatch.setattr(api, "start", started.append)
    with pytest.raises(ValueError):
        api.repick(d.name, "x", "gpt")
    api.repick(d.name, "hot takes", "opus")
    st = pipeline.read_json(d / "project.json")["settings"]
    assert (st["guide"], st["claude_model"]) == ("hot takes", "opus")
    assert (d / "transcript.json").exists() and not (d / "clips.json").exists()
    assert not list((d / "out").iterdir()) and started == [d.name]
