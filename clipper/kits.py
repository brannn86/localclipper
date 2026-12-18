"""Brand kits: ~/LocalClipper/kits/<id>/kit.json plus the kit's own copies of its files."""
import json
import re
import shutil
import struct
from pathlib import Path

DEFAULT = {"name": "New kit", "logo": None, "logo_x": 0.805, "logo_y": 0.10, "logo_size": 0.15, "logo_opacity": 0.9,
           "font_file": None, "font": "Montserrat ExtraBold", "color": "#FFFFFF", "highlight": "#FF6B3D",
           "outline": "#000000", "uppercase": True, "sub_size": 1.0, "sub_y": 0.68, "intro": None, "outro": None, "music": None, "music_vol": 0}
SLOTS = {  # file slot → allowed extensions
    "logo": {".png", ".jpg", ".jpeg", ".webp"},
    "font_file": {".ttf", ".otf"},
    "intro": {".mp4", ".mov", ".webm", ".mkv", ".m4v"},
    "outro": {".mp4", ".mov", ".webm", ".mkv", ".m4v"},
    "music": {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"},
}
LIMITS = (("logo_size", 0.05, 0.4), ("logo_opacity", 0.1, 1.0), ("music_vol", -24, 12),
          ("logo_x", 0.0, 1.0), ("logo_y", 0.0, 0.95), ("sub_size", 0.5, 2.0), ("sub_y", 0.1, 0.98))
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def folder():
    from .pipeline import ROOT  # lazy: pipeline imports render, which imports this
    return ROOT / "kits"


def kit_dir(kid):
    """The kit's folder; refuses ids that would point anywhere else."""
    d = folder() / str(kid)
    if d.parent != folder() or not (d / "kit.json").is_file():
        raise ValueError(f"Unknown kit: {kid}")
    return d


def load(kid):
    raw = json.loads((kit_dir(kid) / "kit.json").read_text(encoding="utf-8"))
    if "logo_x" not in raw and "logo_pos" in raw:  # kits saved before free positioning: same spot (TikTok margins)
        s = raw.get("logo_size", DEFAULT["logo_size"])
        raw["logo_x"] = 0.05 + s / 2 if raw["logo_pos"] == "top-left" else 0.88 - s / 2
    return {**DEFAULT, **raw, "id": kid}


def clamp(v, lo, hi):
    return min(hi, max(lo, float(v)))


def list_kits():
    if not folder().is_dir():
        return []
    return sorted((load(d.name) for d in folder().iterdir() if (d / "kit.json").is_file()),
                  key=lambda k: k["name"].lower())


def _write(d, kit):
    tmp = d / "kit.tmp"
    tmp.write_text(json.dumps({k: kit[k] for k in DEFAULT}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / "kit.json")


def save(kit):
    """Creates (no id) or updates a kit's settings. File slots are only changed by set_file/clear_file."""
    kit = {**DEFAULT, **kit}
    if not str(kit["name"]).strip():
        raise ValueError("Kit name can't be empty")
    for k in ("color", "highlight", "outline"):
        if not COLOR.match(str(kit[k])):
            raise ValueError(f"{k} must be a #RRGGBB color")
    for k, lo, hi in LIMITS:
        kit[k] = clamp(kit[k], lo, hi)
    if kit.get("id"):
        d = kit_dir(kit["id"])
        old = load(kit["id"])
        kit.update({s: old[s] for s in SLOTS})
        kit["font"] = old["font"] if old["font_file"] else kit["font"]
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", kit["name"].lower()).strip("-") or "kit"
        d, n = folder() / slug, 2
        while d.exists():
            d, n = folder() / f"{slug}-{n}", n + 1
        d.mkdir(parents=True)
        kit.update({s: None for s in SLOTS})
    _write(d, kit)
    return load(d.name)


def delete(kid):
    shutil.rmtree(kit_dir(kid))


def set_file(kid, slot, src):
    """Copies a file into the kit (replacing that slot's old file). A font also sets the kit's font name."""
    src = Path(src)
    if slot not in SLOTS:
        raise ValueError(f"Unknown slot: {slot}")
    if src.suffix.lower() not in SLOTS[slot]:
        raise ValueError(f"{slot} must be one of: {', '.join(sorted(SLOTS[slot]))}")
    d, kit = kit_dir(kid), load(kid)
    name = slot + src.suffix.lower()
    font = font_name(src) if slot == "font_file" else None  # read before copying: a bad font changes nothing
    if kit[slot] and kit[slot] != name:
        (d / kit[slot]).unlink(missing_ok=True)
    shutil.copyfile(src, d / name)
    kit[slot] = name
    if font:
        kit["font"] = font
    _write(d, kit)
    return load(kid)


def clear_file(kid, slot):
    if slot not in SLOTS:
        raise ValueError(f"Unknown slot: {slot}")
    d, kit = kit_dir(kid), load(kid)
    if kit[slot]:
        (d / kit[slot]).unlink(missing_ok=True)
    kit[slot] = None
    if slot == "font_file":
        kit["font"] = DEFAULT["font"]
    _write(d, kit)
    return load(kid)


def resolve(kid):
    """Kit with absolute file paths for rendering, or None (no kit chosen, or it was deleted)."""
    try:
        kit, d = load(kid), kit_dir(kid)
    except (ValueError, TypeError):
        return None
    return {**kit, **{s: (d / kit[s] if kit[s] and (d / kit[s]).is_file() else None) for s in SLOTS}}


def font_name(path):
    """Full font name from a TTF/OTF 'name' table (what libass matches the ASS Fontname against)."""
    data = Path(path).read_bytes()
    try:
        n = struct.unpack(">H", data[4:6])[0]
        table = next(struct.unpack(">II", data[12 + 16 * i + 8:12 + 16 * i + 16])[0]
                     for i in range(n) if data[12 + 16 * i:12 + 16 * i + 4] == b"name")
        count, strings = struct.unpack(">HH", data[table + 2:table + 6])
        names = {}
        for i in range(count):
            pid, _, _, nid, length, off = struct.unpack(">HHHHHH", data[table + 6 + 12 * i:table + 18 + 12 * i])
            raw = data[table + strings + off:table + strings + off + length]
            if nid in (1, 4) and (nid, pid) not in names:
                names[(nid, pid)] = raw.decode("utf-16-be" if pid in (0, 3) else "latin-1", errors="replace")
    except (StopIteration, struct.error):
        raise ValueError(f"Not a readable font file: {Path(path).name}")
    for key in ((4, 3), (4, 1), (4, 0), (1, 3), (1, 1)):  # full name, Windows table first
        if names.get(key, "").strip():
            return names[key].strip()
    raise ValueError(f"Font has no name: {Path(path).name}")
