"""Entry point for Maestra Voiceover Automation v4.0 (Hexagonal + Plugin)."""
import argparse
import sys
from pathlib import Path

from config import BATCH_SIZE, DEFAULT_SEGMENT_SECONDS, MAX_SEGMENT_SECONDS
from bootstrap import create_app, shutdown_app
from core import events
from models import RunContext
from languages import resolve_cli_job, ask_job_config
from profiles import build_pairs


def main():
    ap = argparse.ArgumentParser(
        description="Maestra voiceover automation v4.0 (hexagonal plugin architecture)"
    )
    ap.add_argument("--cli", action="store_true",
                    help="run headless from the command line instead of the GUI")
    ap.add_argument("input", nargs="?", help="media file path (CLI mode)")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    ap.add_argument("--skip-cut", action="store_true",
                    help="reuse existing chunks/ instead of cutting again")
    ap.add_argument("--select-chunks", type=str, default=None,
                    help="comma-separated chunk numbers, e.g. 1,3,5,7 (CLI mode)")
    ap.add_argument("--chunk-length", type=int, default=DEFAULT_SEGMENT_SECONDS)
    ap.add_argument("--stage", choices=["both", "stage2"], default="both")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--no-cleanup", action="store_true",
                    help="do not delete working folders even if all dubbed")
    ap.add_argument("--source", default=None, help="spoken language (in languages.json)")
    ap.add_argument("--target", default=None, help="target language for chosen source")
    ap.add_argument("--speaker", default=None, help="speaker for chosen target")
    args = ap.parse_args()

    if not args.cli:
        from gui import launch_gui
        launch_gui()
        return

    # Boot the plugin architecture
    from config import needs_headful
    ctx, plugins = create_app(headless=True)
    media = ctx.get_adapter("media")

    if not media.is_available():
        print("ERROR: ffmpeg not found on PATH. Install it and try again.")
        sys.exit(1)

    job = resolve_cli_job(args)

    seg = max(1, min(MAX_SEGMENT_SECONDS, args.chunk_length))
    if args.skip_cut or args.stage == "stage2":
        all_chunks = media.list_existing_chunks()
        if not all_chunks:
            print("No existing chunks to reuse. Run without --skip-cut first.")
            sys.exit(1)
        print(f"Reusing {len(all_chunks)} existing chunk(s).")
    else:
        if not args.input:
            print("CLI mode needs an input file path.")
            sys.exit(1)
        all_chunks = media.cut_into_chunks(Path(args.input), seg)

    if args.select_chunks:
        wanted = {int(x) for x in args.select_chunks.split(",") if x.strip().isdigit()}
        selected = [p for p in all_chunks if int(p.stem) in wanted]
    else:
        selected = all_chunks

    if not selected:
        print("No chunks selected.")
        sys.exit(1)

    pairs = build_pairs(selected)
    print(f"Mapped {len(pairs)} chunk(s) -> profiles "
          f"{pairs[0][0]} .. {pairs[-1][0]}")

    # Still use pipeline.py for orchestration (it will be migrated to event-driven later)
    from pipeline import run_pipeline
    run_ctx = RunContext(
        job=job,
        batch_size=max(1, args.batch_size),
        resume=args.resume,
        stage2_only=(args.stage == "stage2"),
        do_verify=not args.no_verify,
        do_cleanup=not args.no_cleanup,
    )
    run_pipeline(pairs, run_ctx, app_ctx=ctx)

    # Publish completion event
    shutdown_app(ctx, plugins)
    ctx.event_bus.publish(events.PIPELINE_COMPLETED, {
        "message": f"{len(pairs)} chunk(s) processed."
    })


if __name__ == "__main__":
    main()
