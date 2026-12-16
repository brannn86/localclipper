"""Which parts of the source a clip plays, in output order: the cold open, then the clip."""

COLD_MIN, COLD_MAX = 1.0, 5.0  # sensible cold-open length, seconds


def options(settings, clip):
    """Project defaults, overridden per clip by the editor (None/missing = use the project's)."""
    pick = lambda clip_key, key, d: clip[clip_key] if clip.get(clip_key) is not None else settings.get(key, d)
    return {"cold_open": pick("cold_open_on", "cold_open", False), "zoom": pick("zoom_on", "zoom", True)}


def pieces(clip, opts=None):
    """[(start, end, kind)] in source seconds, in play order; kind is "cold" (cold open) or "main"."""
    out = [(clip["start"], clip["end"], "main")]
    opts = opts or {}
    co = clip.get("cold_open")
    if opts.get("cold_open") and co and clip["start"] <= co["start"] < co["end"] <= clip["end"] \
            and COLD_MIN <= co["end"] - co["start"] <= COLD_MAX:
        out.insert(0, (co["start"], co["end"], "cold"))
    return out


def place(pcs, t, kinds=("main",)):
    """Output times at which source time t plays (several if a cold open repeats it)."""
    out, off = [], 0.0
    for a, b, kind in pcs:
        if kind in kinds and a <= t < b:
            out.append(off + t - a)
        off += b - a
    return out


def map_words(pcs, words):
    """Words re-timed onto the output timeline, once per piece they fall in (start inside the piece)."""
    out, off, prev = [], 0.0, None
    for a, b, kind in pcs:
        first = True
        for w in words:
            if a <= w["start"] < b:
                # brk: a subtitle line must not run from the cold open into the clip
                out.append({**w, "start": off + w["start"] - a, "end": off + min(w["end"], b) - a,
                            "brk": first and prev is not None and kind != prev,
                            "cap": off + b - a if kind == "cold" else None})  # subtitles never linger past it
                first = False
        off, prev = off + b - a, kind
    return out
