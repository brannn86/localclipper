"""Moment picking via the user's Claude login (`claude -p`, no API key)."""
import json
import shutil
import subprocess
import tempfile

SCHEMA = {
    "type": "object",
    "properties": {"clips": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "start": {"type": "number"}, "end": {"type": "number"},
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "reason": {"type": "string"}, "title": {"type": "string"}, "hook": {"type": "string"},
            "caption": {"type": "string"}, "hashtags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["start", "end", "score", "reason", "title", "hook", "caption", "hashtags"],
    }}},
    "required": ["clips"],
}

SYSTEM = """You are a senior short-form video editor for podcasts (TikTok, Reels, Shorts).
From a timestamped transcript you pick self-contained moments that hook in the first 3 seconds,
make sense without context, and end on a payoff (punchline, insight, strong opinion, story ending).
Lines like (laughter), (applause) or (music) are sounds detected in the audio: real laughter is strong
evidence a moment is funny, and a clip that ends on it lands well.
Never cut mid-sentence. Write title, hook (max 6 words, shown on screen for 2 seconds), caption and 3-6 hashtags
in the same language as the transcript (Indonesian, Sundanese or English)."""


def transcript_text(t):
    """Timestamped segments, with detected sounds as their own (laughter)/(applause)/(music) lines."""
    rows = [(s["start"], f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}") for s in t["segments"]]
    rows += [(g["start"], f"[{g['start']:.1f}-{g['end']:.1f}] ({g['tag']})") for g in t.get("tags", [])]
    return "\n".join(r for _, r in sorted(rows, key=lambda r: r[0]))


def ask_claude(prompt, model="sonnet", timeout=600, schema=SCHEMA, system=SYSTEM):
    exe = shutil.which("claude")  # full path: on Windows it may be claude.cmd, which CreateProcess won't find by name
    if not exe:
        raise RuntimeError("Claude Code not found. Install it from Settings, then log in.")
    cmd = [exe, "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
           "--model", model, "--system-prompt", system, "--tools", "", "--no-session-persistence",
           # keeps the user's CLAUDE.md, plugins and MCP servers out: ~68k → ~1k tokens of overhead
           "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
    with tempfile.TemporaryDirectory() as cwd:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                           encoding="utf-8")
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Claude CLI failed: {(p.stderr or p.stdout).strip()[-500:]}")
    if out.get("is_error") or not out.get("structured_output"):
        # usage-limit and login errors arrive here as text in `result`
        raise RuntimeError(f"Claude: {out.get('result') or out.get('subtype')}")
    return out["structured_output"]["clips"]  # both schemas return {"clips": [...]}


PAUSE = 0.6  # a silence this long counts as a sentence end (Indonesian transcripts have little punctuation)


def _ends(transcript):
    """Flat word list and the indexes where a clip may end: punctuation, segment end or a pause."""
    words, seg_ends = [], set()
    for s in transcript["segments"]:
        words += s["words"]
        if s["words"]:
            seg_ends.add(len(words) - 1)
    ok = {i for i, w in enumerate(words)
          if i in seg_ends or w["w"].rstrip()[-1:] in ".?!…"
          or (i + 1 < len(words) and words[i + 1]["start"] - w["end"] >= PAUSE)}
    return words, ok


def clean(raw, transcript, n, min_len, max_len):
    """Snap Claude's times to sentence ends, enforce length, drop overlaps, best n by score."""
    words, ok = _ends(transcript)
    if not words:
        return []
    dur = transcript["duration"]
    out = []
    for c in sorted(raw, key=lambda c: -c["score"]):
        i0 = min(range(len(words)), key=lambda i: abs(words[i]["start"] - c["start"]))
        first = words[i0]
        fits = [i for i in range(i0, len(words)) if words[i]["end"] - first["start"] <= max_len]
        if not fits:
            continue
        good = [i for i in fits if i in ok and words[i]["end"] - first["start"] >= min_len * 0.8]
        # shortcut: no sentence end in range → nearest word, may cut mid-sentence
        i1 = min(good or fits, key=lambda i: abs(words[i]["end"] - c["end"]))
        last = words[i1]
        nxt = words[i1 + 1]["start"] - 0.05 if i1 + 1 < len(words) else dur
        # breathing room, but never into the next word
        start, end = max(0.0, first["start"] - 0.15), min(dur, max(last["end"], min(last["end"] + 0.35, nxt)))
        if end - start < min_len * 0.8:
            continue
        if any(start < o["end"] and o["start"] < end for o in out):
            continue
        out.append({**c, "start": round(start, 2), "end": round(end, 2)})
        if len(out) == n:
            break
    for i, c in enumerate(out, 1):
        c["id"] = i
        c["hashtags"] = [h if h.startswith("#") else f"#{h}" for h in c["hashtags"]]
    return out


MODELS = ["sonnet", "opus", "haiku"]  # Claude Code aliases: always the latest of each

PRESETS = {  # built-in instruction presets; users can add their own (stored in presets.json)
    "Educational": "Pick moments where one clear, practical insight or tip is explained completely. "
                   "Prefer clips that teach something a viewer can use right away.",
    "Funny": "Pick the funniest moments: jokes, banter, laughter, absurd or awkward stories. "
             "The punchline must be inside the clip.",
    "Hot takes": "Pick strong opinions, controversial statements and disagreements that make viewers want to comment.",
    "Stories": "Pick personal stories with a clear setup, tension and ending.",
    "Emotional": "Pick emotional, vulnerable or inspiring moments.",
}


def build_prompt(transcript, n, min_len, max_len, guide=""):
    rules = (f"Pick the {n + 3} best clip moments, each {min_len}-{max_len} seconds long, ranked by viral potential "
             f"(score 0-100). start/end are seconds from the transcript timestamps. Clips must not overlap.")
    if guide.strip():
        # user's own direction outranks our taste, but not the hard rules above
        rules += ("\n\nEDITOR INSTRUCTIONS (follow these first when choosing moments and writing titles, hooks and "
                  f"captions; the length and overlap rules above still apply):\n{guide.strip()}")
    return f"{rules}\n\nTRANSCRIPT (language: {transcript['lang']}):\n{transcript_text(transcript)}"


def pick(transcript, n=8, min_len=30, max_len=60, model="sonnet", guide=""):
    prompt = build_prompt(transcript, n, min_len, max_len, guide)
    clips = clean(ask_claude(prompt, model), transcript, n, min_len, max_len)
    if not clips:
        clips = clean(ask_claude(prompt + "\n\nYour previous answer had no usable clips. Follow the length rule exactly.", model),
                      transcript, n, min_len, max_len)
    if not clips:
        raise RuntimeError("Claude returned no usable clips. Try a different length range.")
    return clips


WRITE_SYSTEM = """You are a senior short-form video editor for podcasts (TikTok, Reels, Shorts).
For each finished clip you get its exact words, numbered; (laughter), (applause) or (music) mark sounds detected
in the audio at that point. Write everything from what is actually said in
THAT clip: title, hook (max 6 words, shown on screen for 2 seconds, must match this clip's content),
caption and 3-6 hashtags, in the same language as the clip (Indonesian, Sundanese or English).
zoom: 1-2 word numbers where the video should punch in (the key word of the punchline or the strongest claim).
cold_open: the single most gripping 1.5-4 second line, shown before the clip starts as a teaser
(from/to word numbers, a complete phrase, NOT from the first 3 seconds); empty list if nothing works."""

SFX_RULES = """
Also add sound effects from the library below, only where one makes a moment land harder (a punchline, an
awkward pause, a burn, a fail). Most clips need 0-2; never more than one every 8 seconds; an empty list is fine.
Each effect plays right after the numbered word. Choose effects whose name fits the moment.
Real (laughter) already lands the joke: put an effect on the punchline word before it, never on top of it.
SOUND EFFECT LIBRARY: """


def write(clips, transcript, model="sonnet", guide="", sfx_names=()):
    """Second pass on the final clips: text written from each clip's real words, sound effects, punch-in
    zooms and a cold-open suggestion.

    Fixes hooks that described a neighbouring moment (the first pass sees the whole transcript at once)."""
    words = [w for s in transcript["segments"] for w in s["words"]]
    per = {c["id"]: [w for w in words if c["start"] <= w["start"] < c["end"]] for c in clips}
    item = {"id": {"type": "integer", "enum": list(per)}, "title": {"type": "string"}, "hook": {"type": "string"},
            "caption": {"type": "string"}, "hashtags": {"type": "array", "items": {"type": "string"}}}
    item["zoom"] = {"type": "array", "items": {"type": "integer"}, "maxItems": 2}
    item["cold_open"] = {"type": "array", "maxItems": 1, "items": {"type": "object", "required": ["from", "to"],
                         "properties": {"from": {"type": "integer"}, "to": {"type": "integer"}}}}
    if sfx_names:
        item["sfx"] = {"type": "array", "items": {"type": "object", "properties": {
            "word": {"type": "integer"}, "name": {"type": "string", "enum": list(sfx_names)}},
            "required": ["word", "name"]}}
    schema = {"type": "object", "required": ["clips"], "properties": {"clips": {"type": "array", "items": {
        "type": "object", "properties": item, "required": list(item)}}}}
    prompt = "Write the text for each clip." + (SFX_RULES + ", ".join(sfx_names) if sfx_names else "")
    if guide.strip():
        prompt += f"\n\nEDITOR INSTRUCTIONS (follow these for titles, hooks, captions and effects):\n{guide.strip()}"
    for c in clips:
        items = [(w["start"], f"{i}:{w['w']}") for i, w in enumerate(per[c["id"]])]
        items += [(g["start"], f"({g['tag']})") for g in transcript.get("tags", []) if c["start"] <= g["start"] < c["end"]]
        prompt += f"\n\nCLIP {c['id']} ({c['end'] - c['start']:.0f}s):\n" + " ".join(x for _, x in sorted(items, key=lambda x: x[0]))
    by_id = {r["id"]: r for r in ask_claude(prompt, model, schema=schema, system=WRITE_SYSTEM)}
    from . import edit, sfx
    for c in clips:
        r, ws = by_id.get(c["id"]), per[c["id"]]
        if r:
            c.update({k: r[k] for k in ("title", "hook", "caption") if r.get(k)})
            if r.get("hashtags"):
                c["hashtags"] = [h if h.startswith("#") else f"#{h}" for h in r["hashtags"]]
        placed = [{"at": round(ws[e["word"]]["end"], 2), "name": e["name"], "vol": 0}
                  for e in (r or {}).get("sfx", []) if 0 <= e["word"] < len(ws) and e["name"] in sfx_names]
        c["sfx"] = sfx.thin(placed, c["start"], c["end"])
        c["zooms"] = []
        for i in sorted({i for i in (r or {}).get("zoom", []) if 0 <= i < len(ws)}):
            z = {"start": round(max(c["start"], ws[i]["start"] - 0.05), 2), "end": round(min(c["end"], ws[i]["start"] + 1.4), 2)}
            if not c["zooms"] or z["start"] >= c["zooms"][-1]["end"]:
                c["zooms"].append(z)
        c["cold_open"] = None
        for co in (r or {}).get("cold_open", [])[:1]:
            if 0 <= co["from"] <= co["to"] < len(ws):
                a, b = round(ws[co["from"]]["start"] - 0.05, 2), round(min(c["end"], ws[co["to"]]["end"] + 0.12), 2)
                if a >= c["start"] + 3 and edit.COLD_MIN <= b - a <= edit.COLD_MAX:
                    c["cold_open"] = {"start": a, "end": b}
    return clips
