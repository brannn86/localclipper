"""Word-by-word highlighted subtitles (ASS) for one clip."""
from . import edit

SAFE_ZONES = {  # fraction of frame covered by platform UI (PLAN §4)
    "TikTok": {"top": .10, "bottom": .20, "left": .05, "right": .12},
    "Reels": {"top": .12, "bottom": .20, "left": .05, "right": .10},
    "Shorts": {"top": .10, "bottom": .18, "left": .05, "right": .12},
    "none": {"top": .05, "bottom": .05, "left": .05, "right": .05},
}

DEFAULT_STYLE = {"font": "Montserrat ExtraBold", "color": "#FFFFFF", "highlight": "#FF6B3D", "outline": "#000000",
                 "words_per_line": 4, "uppercase": True, "sub_size": 1.0, "sub_y": 0.68}  # sub_y: bottom of the lines, fraction from top


def _color(hex_rgb):
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H00{b}{g}{r}".upper()


def _t(sec):
    cs = max(0, round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _esc(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def lines(words, per_line, gap=0.6):
    """Group words into display lines: max per_line words, break on pauses and sentence ends."""
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= per_line or w["start"] - cur[-1]["end"] > gap or cur[-1]["w"][-1:] in ".?!"
                    or w.get("brk")):
            out.append(cur)
            cur = []
        cur.append(w)
    return out + [cur] if cur else out


def hook_dur(clip):
    """Seconds the hook stays up: long enough to read (~3 words/s), then out of the way. Editor can override."""
    if clip.get("hook_dur"):
        return clip["hook_dur"]
    return min(3.0, max(1.5, 1 + 0.3 * len(clip.get("hook", "").split())))


def build_ass(clip, transcript, w, h, style=None, safe="TikTok", pcs=None):
    """pcs: edit.pieces() result; words are re-timed onto the output timeline (cuts, cold open)."""
    st = {**DEFAULT_STYLE, **(style or {})}
    z = SAFE_ZONES[safe if h > w else "none"]
    vertical = h > w
    size = round(w * (0.075 if vertical else 0.045) * min(2.0, max(0.5, float(st["sub_size"]))))
    ml, mr = round(w * z["left"]), round(w * z["right"])  # hook keeps the platform margins
    side = round(w * 0.05)  # subtitles: safe zone is only a guide in the editor, not enforced
    margin_v = round(h * (1 - min(0.98, max(0.1, float(st["sub_y"])))))
    hook_v = round(h * (z["top"] + 0.04))

    s0, s1 = clip["start"], clip["end"]
    edits = clip.get("word_edits") or {}  # editor changes, keyed by the word's original start (survives trims)
    words = [{**x, **edits.get(f"{x['start']:.2f}", {})} for seg in transcript["segments"] for x in seg["words"]
             if x["start"] >= s0 - 0.05 and x["end"] <= s1 + 0.05]
    words = [x for x in words if x["w"]]  # empty text = removed in the editor
    pcs = pcs or [(s0, s1, "main")]
    words = edit.map_words(pcs, words)
    total = sum(b - a for a, b, _ in pcs)
    if st["uppercase"]:
        words = [{**x, "w": x["w"].upper()} for x in words]

    hi = _color(st["highlight"])
    events = []
    groups = lines(words, st["words_per_line"])
    for n, line in enumerate(groups):
        next_start = groups[n + 1][0]["start"] if n + 1 < len(groups) else float("inf")
        for i, word in enumerate(line):
            start = word["start"]
            # last word lingers 0.25 s, but never into the next line (two lines would stack)
            end = line[i + 1]["start"] if i + 1 < len(line) else min(word["end"] + 0.25, next_start, total,
                                                                      word.get("cap") or total)
            text = " ".join(f"{{\\c{hi}&\\fscx108\\fscy108}}{_esc(x['w'])}{{\\r}}" if x is word else _esc(x["w"]) for x in line)
            events.append(f"Dialogue: 0,{_t(start)},{_t(end)},Sub,,0,0,0,,{text}")
    if clip.get("hook"):
        end = min(hook_dur(clip), total)
        events.insert(0, f"Dialogue: 1,{_t(0)},{_t(end)},Hook,,0,0,0,,{{\\fad(0,300)}}{_esc(clip['hook'])}")

    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{st['font']},{size},{_color(st['color'])}&,&H000000FF&,{_color(st['outline'])}&,&H80000000&,-1,0,0,0,100,100,0,0,1,{max(2, size // 12)},0,2,{side},{side},{margin_v},1
Style: Hook,{st['font']},{round(size * 0.7)},&H00111111&,&H000000FF&,&H00FFFFFF&,&H00FFFFFF&,-1,0,0,0,100,100,0,0,3,{max(4, size // 6)},0,8,{ml},{mr},{hook_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n"
