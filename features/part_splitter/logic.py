"""Part Splitter logic: split long media into <=9min parts and extract audio.

If media is <=9min: just extract audio, no splitting needed.
If media is >9min: calculate parts, extract audio for the selected part only.

Naming: {stem}_part{N}_of{M}.mp3
"""
import subprocess
import shutil
from pathlib import Path
from typing import Optional


MAX_PART_SECONDS = 9 * 60  # 9 minutes = 540 seconds


def media_duration(media: Path) -> Optional[float]:
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", str(media)]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
        return float(out)
    except (subprocess.CalledProcessError, ValueError):
        return None


def calculate_parts(duration_sec: float) -> int:
    """How many 9-min parts does this media need?"""
    import math
    return math.ceil(duration_sec / MAX_PART_SECONDS)


def extract_part_audio(media: Path, part_number: int, total_parts: int,
                       duration_sec: float, output_dir: Path) -> Path:
    """Extract audio for a specific part.

    Part numbering is 1-based.
    """
    start = (part_number - 1) * MAX_PART_SECONDS
    end = min(part_number * MAX_PART_SECONDS, duration_sec)
    length = end - start

    out_name = f"{media.stem}_part{part_number}_of{total_parts}.mp3"
    out_path = output_dir / out_name

    cmd = ["ffmpeg", "-y", "-i", str(media),
           "-ss", str(start), "-t", str(length),
           "-vn", "-acodec", "libmp3lame", "-q:a", "2",
           str(out_path)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_path


def run_part_split(media_path: str, output_dir: Optional[str] = None,
                   part_number: Optional[int] = None) -> dict:
    """Split media into parts and extract audio for the selected part.

    Args:
        media_path: source video/audio file
        output_dir: where to write the part audio
        part_number: which part to extract (1-based). If None and media >9min,
                     returns part info without extracting (caller must ask user).

    Returns:
        If media <=9min:
            {"audio_path": str, "total_parts": 1, "part_number": 1, "needs_choice": False}
        If media >9min and part_number given:
            {"audio_path": str, "total_parts": N, "part_number": M, "needs_choice": False}
        If media >9min and part_number NOT given:
            {"total_parts": N, "duration_sec": float, "needs_choice": True, "parts": [...]}
    """
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"{tool} not found on PATH.")

    media = Path(media_path)
    if not media.exists():
        raise FileNotFoundError(f"Media not found: {media}")

    dur = media_duration(media)
    if dur is None:
        raise RuntimeError(f"Could not read duration of {media}")

    if output_dir:
        out_dir = Path(output_dir)
    else:
        out_dir = media.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    total_parts = calculate_parts(dur)

    # Short enough, no splitting needed
    if total_parts == 1:
        # Just extract audio
        out_path = out_dir / f"{media.stem}.mp3"
        if media.suffix.lower() == ".mp3":
            out_path = media
        else:
            cmd = ["ffmpeg", "-y", "-i", str(media), "-vn",
                   "-acodec", "libmp3lame", "-q:a", "2", str(out_path)]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        print(f"  Media is {dur:.0f}s (<= 9min). No splitting needed.")
        return {
            "audio_path": str(out_path),
            "total_parts": 1,
            "part_number": 1,
            "needs_choice": False,
            "duration_sec": dur,
        }

    # Needs splitting
    print(f"  Media is {dur:.0f}s ({dur/60:.1f}min) -> {total_parts} parts of <= 9min each.")

    if part_number is None:
        # Return part info so caller can ask user
        parts = []
        for i in range(1, total_parts + 1):
            start = (i - 1) * MAX_PART_SECONDS
            end = min(i * MAX_PART_SECONDS, dur)
            parts.append({
                "part": i,
                "start_sec": start,
                "end_sec": end,
                "duration_sec": end - start,
                "label": f"Part {i}: {int(start//60)}:{int(start%60):02d} - {int(end//60)}:{int(end%60):02d}",
            })
        return {
            "total_parts": total_parts,
            "duration_sec": dur,
            "needs_choice": True,
            "parts": parts,
            "media_path": str(media),
        }

    # Extract the selected part
    if part_number < 1 or part_number > total_parts:
        raise ValueError(f"Part {part_number} invalid. Must be 1-{total_parts}.")

    audio_path = extract_part_audio(media, part_number, total_parts, dur, out_dir)
    print(f"  Extracted Part {part_number}/{total_parts} -> {audio_path}")

    return {
        "audio_path": str(audio_path),
        "total_parts": total_parts,
        "part_number": part_number,
        "needs_choice": False,
        "duration_sec": dur,
    }
