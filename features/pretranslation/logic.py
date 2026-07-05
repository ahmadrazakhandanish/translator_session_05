"""PreTranslation orchestrator: chains sanitize -> split -> media_split.

Input:  raw transcript .txt + source media file
Output: clips/ directory with per-turn mp3 clips ready for dubbing

This is the "preparation" stage before the actual dubbing pipeline runs.
After this completes, the user can feed the clips/ to the multi_speaker plugin.
"""
from pathlib import Path
from typing import Optional

from features.sanitizer.logic import run_sanitize
from features.transcript_splitter.logic import run_split
from features.media_splitter.logic import run_media_split


def run_pretranslation(transcript_path: str, media_path: str,
                       output_dir: Optional[str] = None,
                       split_mode: str = "sentence",
                       workers: int = 8) -> dict:
    """Run the full pre-translation pipeline.

    Steps:
        1. Sanitize transcript -> .clean.json
        2. Split long turns -> .chunks.json
        3. Cut media into clips -> clips/*.mp3

    Args:
        transcript_path: path to raw .txt transcript
        media_path: path to source video/audio
        output_dir: base output directory (defaults to dub_<media_stem>/)
        split_mode: "sentence" or "duration"
        workers: parallel ffmpeg workers for media splitting

    Returns:
        {"output_dir": str, "clean_json": str, "chunks_json": str,
         "clips_dir": str, "clips_made": int}
    """
    transcript = Path(transcript_path)
    media = Path(media_path)

    if not transcript.exists():
        raise FileNotFoundError(f"Transcript not found: {transcript}")
    if not media.exists():
        raise FileNotFoundError(f"Media not found: {media}")

    # Determine output directory
    if output_dir:
        run_dir = Path(output_dir)
    else:
        run_dir = media.parent / f"dub_{media.stem}"
        n = 2
        while run_dir.exists():
            run_dir = media.parent / f"dub_{media.stem}_{n}"
            n += 1

    clips_dir = run_dir / "clips"
    for d in (run_dir, clips_dir):
        d.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print(f"  Transcript: {transcript}")
    print(f"  Media:      {media}")
    print(f"  OUTPUT:     {run_dir}")
    print("=" * 60, flush=True)

    # Step 1: Sanitize
    print("\n  [1/3] Sanitizing transcript...", flush=True)
    sanitize_result = run_sanitize(
        transcript_path=str(transcript),
        output_dir=str(run_dir),
    )
    clean_json = sanitize_result["clean_json"]
    print(f"  -> {sanitize_result['clean']} clean turns, "
          f"{sanitize_result['quarantined']} quarantined", flush=True)

    if sanitize_result["clean"] == 0:
        raise ValueError("Sanitizer produced 0 clean turns. Check transcript format.")

    # Step 2: Split
    print("\n  [2/3] Splitting long turns...", flush=True)
    split_result = run_split(
        clean_json_path=clean_json,
        output_path=str(run_dir / "transcript.chunks.json"),
        mode=split_mode,
    )
    chunks_json = split_result["chunks_json"]
    print(f"  -> {split_result['total_chunks']} chunks "
          f"({split_result['split_count']} from split turns)", flush=True)

    if split_result["total_chunks"] == 0:
        raise ValueError("Splitter produced 0 chunks.")

    # Step 3: Cut media
    print("\n  [3/3] Cutting media into clips...", flush=True)
    media_result = run_media_split(
        media_path=str(media),
        chunks_json_path=chunks_json,
        output_dir=str(clips_dir),
        workers=workers,
    )
    print(f"  -> {media_result['clips_made']} clips in {clips_dir}/", flush=True)

    if media_result["clips_made"] == 0:
        raise ValueError("Media splitter produced 0 clips.")

    # Done
    print("\n" + "=" * 60)
    print(f"  PRE-TRANSLATION COMPLETE")
    print(f"  {media_result['clips_made']} clip(s) ready in: {clips_dir}")
    print(f"  Next: assign voices and dub (multi_speaker plugin)")
    print("=" * 60, flush=True)

    return {
        "output_dir": str(run_dir),
        "clean_json": clean_json,
        "chunks_json": chunks_json,
        "clips_dir": str(clips_dir),
        "clips_made": media_result["clips_made"],
    }
