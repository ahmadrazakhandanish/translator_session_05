"""Merge & Combine business logic.
Stitches translated (dubbed) chunks back into one audio track, and
optionally muxes that track onto the original video/audio's picture track.

Supports both chunk layouts transparently (auto-detected from the folder):
  - single-speaker: chunks/N.mp3 style - fixed-length sequential slices with
    no gaps -> plain in-order concatenation.
  - multi-speaker: NN_Speaker_MMmSSs-MMmSSs.mp3 style - variable-length,
    per-speaker clips with timestamps in the filename -> each dubbed clip is
    placed on a silent timeline at its original start time.

Known limitation: translated speech is rarely the exact same length as the
original. Single-speaker mode assumes chunk-for-chunk lengths stay close
enough that simple concatenation keeps sync; multi-speaker mode places each
clip at its original start time so drift doesn't accumulate across
speakers, but a clip that runs long can overlap the next one.
"""
import re
from pathlib import Path
from typing import List, Optional, Tuple

from config import log

SINGLE_RE = re.compile(r"^(\d+)\.mp3$", re.IGNORECASE)
MULTI_RE = re.compile(r"^(\d+)_(.+)_(\d+)m(\d+)s-(\d+)m(\d+)s\.mp3$", re.IGNORECASE)

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}


def _parse_multi(name: str) -> Optional[dict]:
    m = MULTI_RE.match(name)
    if not m:
        return None
    idx, speaker, sm, ss, em, es = m.groups()
    return {
        "index": int(idx),
        "speaker": speaker,
        "start": int(sm) * 60 + int(ss),
        "end": int(em) * 60 + int(es),
        "name": name,
    }


def detect_mode(folder: Path) -> Optional[str]:
    """Return 'single', 'multi', or None if the folder matches neither layout."""
    names = [p.name for p in folder.glob("*.mp3")]
    if any(_parse_multi(n) for n in names):
        return "multi"
    if any(SINGLE_RE.match(n) for n in names):
        return "single"
    return None


def _gather_single(folder: Path) -> List[Path]:
    files = [p for p in folder.glob("*.mp3") if SINGLE_RE.match(p.name)]
    return sorted(files, key=lambda p: int(p.stem))


def _gather_multi(folder: Path) -> Tuple[List[Tuple[float, Path]], float]:
    """Returns (placements sorted by start time, latest end-timestamp found)."""
    placements = []
    max_end = 0.0
    for p in folder.glob("*.mp3"):
        info = _parse_multi(p.name)
        if not info:
            continue
        placements.append((float(info["start"]), p))
        max_end = max(max_end, float(info["end"]))
    placements.sort(key=lambda t: t[0])
    return placements, max_end


def run_merge_feature(folder, media, out_path=None, total_duration: Optional[float] = None) -> Path:
    """Merge translated chunks in `folder` into a single audio file.

    Args:
        folder: directory containing the dubbed .mp3 chunks (either layout).
        media: an IMediaMerge adapter instance.
        out_path: where to write the merged audio. Defaults to
                  folder/merged_audio.mp3.
        total_duration: only used for multi-speaker mode, to size the final
                  timeline. If omitted, uses the latest end-timestamp found
                  in the clip filenames.
    """
    folder = Path(folder)
    mode = detect_mode(folder)
    if mode is None:
        raise ValueError(
            f"No recognizable dubbed chunks found in {folder} "
            "(expected 'N.mp3' or 'NN_Speaker_MMmSSs-MMmSSs.mp3')."
        )
    out_path = Path(out_path) if out_path else folder / "merged_audio.mp3"

    if mode == "single":
        files = _gather_single(folder)
        if not files:
            raise ValueError(f"No numbered .mp3 chunks found in {folder}.")
        log("merge", f"single-speaker mode: concatenating {len(files)} chunk(s) in order")
        media.concat_sequential(files, out_path)
    else:
        placements, max_end = _gather_multi(folder)
        if not placements:
            raise ValueError(f"No timestamped .mp3 clips found in {folder}.")
        duration = total_duration or max_end
        log("merge", f"multi-speaker mode: placing {len(placements)} clip(s) on a "
                      f"{duration:.1f}s timeline")
        media.build_timeline(placements, duration, out_path)

    log("merge", f"done -> {out_path}")
    return out_path


def run_merge_and_combine_feature(folder, original_media_path, media, out_path=None) -> Path:
    """Merge translated chunks, then mux the result onto the original
    video/audio's picture track.

    Args:
        folder: directory containing the dubbed .mp3 chunks (either layout).
        original_media_path: the original video (or audio) file to attach
                  the merged translation to.
        media: an IMediaMerge adapter instance.
        out_path: where to write the final combined file. Defaults to
                  folder/combined_output.mp4 (or the original's own
                  container if it's already a video format).
    """
    folder = Path(folder)
    original_media_path = Path(original_media_path)
    if not original_media_path.exists():
        raise ValueError(f"Original media file not found: {original_media_path}")

    total_duration = media.get_duration(original_media_path)
    merged_audio = folder / "_merged_audio_temp.mp3"
    run_merge_feature(folder, media, merged_audio, total_duration=total_duration)

    if out_path is None:
        suffix = original_media_path.suffix if original_media_path.suffix.lower() in VIDEO_EXTS else ".mp4"
        out_path = folder / f"combined_output{suffix}"
    out_path = Path(out_path)

    log("merge", f"muxing merged audio onto {original_media_path.name} -> {out_path}")
    media.mux_into_video(original_media_path, merged_audio, out_path)
    merged_audio.unlink(missing_ok=True)

    log("merge", f"done -> {out_path}")
    return out_path
