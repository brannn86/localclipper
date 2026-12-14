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
Never cut mid-sentence. Write title, hook (max 6 words, shown on screen for 2 seconds), caption and 3-6 hashtags
in the same language as the transcript (Indonesian, Sundanese or English)."""


def transcript_text(t):
    return "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in t["segments"])


def ask_claude(prompt, model="sonnet", timeout=600):
    if not shutil.which("claude"):
        raise RuntimeError("Claude Code CLI not found. Install it and run `claude` once to log in.")
    cmd = ["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
           "--model", model, "--system-prompt", SYSTEM, "--tools", "", "--no-session-persistence",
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
    return out["structured_output"]["clips"]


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
