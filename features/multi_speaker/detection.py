"""Speaker detection: identify speakers from clip filenames or subfolder structure.

Supports two layouts:
  Subfolder-based: clips/<SpeakerName>/*.mp3
  Filename-based:  NN_SpeakerName_startSec_endSec.mp3
                   NN_SpeakerName_00m02s-00m21s.mp3  (human-readable)
  (speaker name can be multi-word with underscores)

Returns a dict mapping speaker_name -> List[Path] of their clips.
"""
from pathlib import Path
from typing import Dict, List, Set
import re


MEDIA_EXTS: Set[str] = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg",
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
}


def list_clips(folder: Path) -> List[Path]:
    """List all media files in a folder, sorted by numeric prefix."""
    clips = [p for p in folder.iterdir()
             if p.is_file() and p.suffix.lower() in MEDIA_EXTS]

    def sort_key(p: Path):
        head = p.stem.split("_", 1)[0]
        return (0, int(head)) if head.isdigit() else (1, p.stem)

    return sorted(clips, key=sort_key)


def _is_timestamp_part(part: str) -> bool:
    """Check if a string looks like a timestamp component.

    Recognizes:
        Pure numbers: 123, 00, 59
        Decimal numbers: 3.5, 0.0
        Human-readable times: 00m02s, 05m06s, 1h30m
        Time ranges: 00m02s-00m21s, 01m09s-02m09s
        Colon times: 0:02, 1:30:05
    """
    if not part:
        return False
    # Pure numeric
    if part.isdigit() or re.match(r'^\d+\.?\d*$', part):
        return True
    # Human-readable time: NNmNNs or NNhNNm or NNmNNs-NNmNNs (range)
    if re.match(r'^\d+[hms]', part):
        return True
    # Time range with dash: 00m02s-00m21s
    if '-' in part and re.match(r'^\d+[hms].*-\d+[hms]', part):
        return True
    # Colon-separated time: 0:02, 1:30:05
    if re.match(r'^\d+:\d+', part):
        return True
    return False


def speaker_from_filename(p: Path) -> str:
    """Extract speaker name from filename.

    Expected formats:
        NN_SpeakerName_startSec_endSec.ext
        NN_Speaker_Name_startSec_endSec.ext  (multi-word)
        NN_Speaker_Name_00m02s-00m21s.ext    (human-readable time range)
        NN_Speaker Name_startSec_endSec.ext  (spaces possible)

    Strategy: strip the leading index and trailing timestamp parts.
    Everything in between is the speaker name.
    """
    stem = p.stem
    parts = stem.split("_")

    # Need at least: index + speaker + timestamp = 3 parts minimum
    if len(parts) < 3:
        return stem  # Can't parse, return whole name

    # First part should be numeric index
    if not parts[0].isdigit():
        return stem

    # Find how many trailing parts are timestamps
    # Walk from the end backwards
    trailing_ts = 0
    for part in reversed(parts):
        if _is_timestamp_part(part):
            trailing_ts += 1
        else:
            break

    # Speaker name is everything between index and trailing timestamps
    if trailing_ts >= 1:
        speaker_parts = parts[1:-trailing_ts]
    else:
        # No trailing timestamps, speaker is everything after index
        speaker_parts = parts[1:]

    if not speaker_parts:
        return "Unknown"

    # Rejoin with space (underscores become spaces in speaker name)
    speaker = " ".join(speaker_parts)
    return speaker


def detect_speakers(folder: Path) -> Dict[str, List[Path]]:
    """Detect speakers and their clips from a folder.

    Strategy:
      1. Check for speaker-named subfolders (each containing clips)
      2. If none, parse speaker from filenames (NN_Speaker_ts.mp3)
      3. If that fails, group all under "Unknown"

    Returns:
        {"SpeakerName": [Path, Path, ...], ...}
    """
    result: Dict[str, List[Path]] = {}

    # Strategy 1: subfolders
    subdirs = [d for d in folder.iterdir() if d.is_dir()]
    speaker_dirs = [d for d in subdirs if list_clips(d)]
    if speaker_dirs:
        for d in speaker_dirs:
            result[d.name] = list_clips(d)
        return result

    # Strategy 2: filename-based
    all_clips = list_clips(folder)
    if not all_clips:
        return result

    for f in all_clips:
        sp = speaker_from_filename(f)
        result.setdefault(sp, []).append(f)

    return result


def summarize_speakers(speakers: Dict[str, List[Path]]) -> str:
    """Human-readable summary of detected speakers."""
    if not speakers:
        return "No speakers detected."
    lines = [f"Detected {len(speakers)} speaker(s):"]
    for name, clips in sorted(speakers.items()):
        lines.append(f"  {name}: {len(clips)} clip(s)")
    return "\n".join(lines)
