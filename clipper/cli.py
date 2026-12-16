"""Command-line pipeline: uv run python -m clipper.cli <file-or-url> [options]
Resume an interrupted project: uv run python -m clipper.cli --resume <project-folder>"""
import argparse
import sys

from . import kits, pick, pipeline


def show(u):
    eta = f" · ~{u['eta'] // 60}m {u['eta'] % 60:02d}s left" if u["eta"] is not None else ""
    step = f" {u['step_pct']}%" if u["step_pct"] is not None else " …"
    sys.stdout.write(f"\r\033[K{u['pct']:5.1f}% | {u['label']}{step}{eta}")
    sys.stdout.flush()


def main():
    a = argparse.ArgumentParser(description="LocalClipper pipeline")
    a.add_argument("source", nargs="?", help="video file or YouTube URL")
    a.add_argument("--resume", metavar="DIR")
    a.add_argument("--clips", type=int, default=8)
    a.add_argument("--min", type=int, default=30, dest="min_len")
    a.add_argument("--max", type=int, default=60, dest="max_len")
    a.add_argument("--model", default="large-v3-turbo", choices=["tiny", "small", "large-v3-turbo", "large-v3"])
    a.add_argument("--lang", choices=["id", "su", "en"], help="default: auto-detect")
    a.add_argument("--formats", default="9x16", help="comma list: 9x16,16x9")
    a.add_argument("--safe", default="TikTok", choices=["TikTok", "Reels", "Shorts"])
    a.add_argument("--guide", default="", help="instructions for Claude, e.g. 'funny moments only'")
    a.add_argument("--claude-model", default="sonnet", choices=pick.MODELS)
    a.add_argument("--kit", help="brand kit id (folder name in ~/LocalClipper/kits)")
    a.add_argument("--no-sfx", action="store_true", help="don't add sound effects")
    a.add_argument("--no-zoom", action="store_true", help="no punch-in zooms")
    a.add_argument("--cold-open", action="store_true", help="start each clip with its best 2-4 s as a teaser")
    a.add_argument("--cpu", action="store_true", help="force CPU for whisper and encoding")
    args = a.parse_args()
    if not args.source and not args.resume:
        a.error("give a video file / URL, or --resume DIR")
    if args.kit and not kits.resolve(args.kit):
        a.error(f"no kit '{args.kit}'; kits: {', '.join(k['id'] for k in kits.list_kits()) or 'none'}")

    d = args.resume or pipeline.new_project(
        args.source, clips=args.clips, min_len=args.min_len, max_len=args.max_len, model=args.model,
        lang=args.lang, formats=args.formats.split(","), safe=args.safe, force_cpu=args.cpu,
        guide=args.guide, claude_model=args.claude_model, kit=args.kit, sfx=not args.no_sfx,
        zoom=not args.no_zoom, cold_open=args.cold_open)
    print(f"Project: {d}")
    try:
        out = pipeline.run(d, show)
    except Exception as e:
        sys.exit(f"\nFailed: {e}\nResume with: uv run python -m clipper.cli --resume {d}")
    print(f"\nClips in: {out}")


if __name__ == "__main__":
    main()
