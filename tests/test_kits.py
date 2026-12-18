import subprocess

import pytest

from clipper import kits, media, pipeline, render


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    return tmp_path


def _make(path, *lavfi, args=()):
    ins = [x for f in lavfi for x in ("-f", "lavfi", "-i", f)]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, *args, str(path)], check=True)
    return path


def test_save_validates_and_keeps_files_out_of_settings(home):
    k = kits.save({"name": "OZ Media", "logo": "../../etc/passwd"})
    assert k["id"] == "oz-media" and k["logo"] is None  # file slots only change via set_file
    assert kits.save({"name": "OZ Media"})["id"] == "oz-media-2"
    assert kits.save({**k, "logo_x": 3, "sub_size": 0.1})["logo_x"] == 1.0
    with pytest.raises(ValueError):
        kits.save({**k, "highlight": "red"})
    assert kits.save({**k, "logo_size": 9})["logo_size"] == 0.4
    for bad in ("..", "../x", "nope"):
        with pytest.raises(ValueError):
            kits.kit_dir(bad)


def test_set_and_clear_file(home, tmp_path):
    k = kits.save({"name": "K"})
    png = _make(tmp_path / "l.png", "color=c=red:s=40x20", args=("-frames:v", "1"))
    k = kits.set_file(k["id"], "logo", png)
    assert k["logo"] == "logo.png" and (home / "kits/k/logo.png").is_file()
    with pytest.raises(ValueError):
        kits.set_file(k["id"], "intro", png)  # wrong type for the slot
    with pytest.raises(ValueError):
        kits.set_file(k["id"], "font_file", tmp_path / "l.png")
    k = kits.clear_file(k["id"], "logo")
    assert k["logo"] is None and not (home / "kits/k/logo.png").exists()
    assert kits.resolve("missing") is None and kits.resolve(None) is None


def test_old_logo_pos_keeps_its_spot(home):
    k = kits.save({"name": "Old"})
    (home / "kits/old/kit.json").write_text('{"name": "Old", "logo_pos": "top-left", "logo_size": 0.2}')
    assert kits.load("old")["logo_x"] == pytest.approx(0.15)


def test_clip_layout_overrides_kit():
    kit = {**kits.DEFAULT, "logo": "L"}
    b = render.brand(kit, {"brand": {"sub_y": 0.4, "logo_x": 0.2}}, "9x16")
    assert (b["style"]["sub_y"], b["style"]["sub_size"], b["logo_at"]) == (0.4, 1.0, [0.2, 0.10])
    assert render.brand(None, {"brand": {"sub_size": 1.5}}, "9x16")["style"] == {"sub_size": 1.5}


def test_brand_switches_and_vertical_only_intro():
    kit = {**kits.DEFAULT, "logo": "L", "intro": "I", "outro": "O", "music": "M"}
    b = render.brand(kit, {"brand": {"outro": False, "highlight": "#00FF00"}}, "9x16")
    assert (b["logo"], b["intro"], b["outro"], b["music"], b["style"]["highlight"]) == ("L", "I", False, "M", "#00FF00")
    land = render.brand(kit, {}, "16x9")
    assert not land["intro"] and not land["outro"] and land["logo"] == "L"
    assert render.brand(None, {}, "9x16")["style"] is None


def test_render_with_full_kit(home, tmp_path):
    src = _make(tmp_path / "src.mp4", "testsrc2=s=640x360:r=25:d=4", "sine=f=440:d=4", args=("-shortest",))
    k = kits.save({"name": "Full"})
    files = {"logo": _make(tmp_path / "l.png", "color=c=red:s=80x40", args=("-frames:v", "1")),
             "intro": _make(tmp_path / "i.mp4", "testsrc=s=540x960:r=30:d=1"),  # no audio track
             "outro": _make(tmp_path / "o.mp4", "testsrc=s=540x960:r=24:d=1", "sine=f=880:d=1", args=("-shortest",)),
             "music": _make(tmp_path / "m.wav", "sine=f=220:d=1.5")}  # shorter than the clip: loops
    for slot, f in files.items():
        kits.set_file(k["id"], slot, f)
    words = [{"w": "hi", "start": 0.5, "end": 0.9}]
    t = {"segments": [{"start": 0, "end": 4, "text": "hi", "words": words}]}
    clip = {"id": 1, "start": 0, "end": 4, "hook": "Hook"}
    (tmp_path / "out").mkdir()
    out = render.render(src, clip, t, tmp_path / "out" / "c.mp4", "9x16", kits.resolve(k["id"]), "TikTok",
                        force_cpu=True)
    info = media.probe(out)
    assert (info["width"], info["height"], info["audio"]) == (1080, 1920, True)
    assert abs(info["duration"] - (1 + 4 + 1 - 2 * render.XFADE)) < 0.1
