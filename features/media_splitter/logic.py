"""Media Splitter logic: cut source media into per-turn mp3 clips.

Input:  source media (video/audio) + .chunks.json
Output: output_dir/*.mp3 (one per turn, named NN_Speaker_timestamp.mp3)

Uses ffmpeg for fast stream-copy audio cutting.
"""
import subprocess
import shutil
from pathlib import Path
from typing import List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
import json


def media_duration(media: Path) -> Optional[float]:
    """Get media duration in seconds via ffprobe."""
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", str(media)]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
        return float(out)
    except (subprocess.CalledProcessError, ValueError):
        return None


def has_video_stream(media: Path) -> bool:
    """Check if media file contains a video stream."""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=codec_type",
           "-of", "default=noprint_wrappers=1:nokey=1", str(media)]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
        return out == "video"
    except subprocess.CalledProcessError:
        return False


def extract_audio(media: Path, dest: Path) -> Path:
    """Extract audio track from video as mp3. Returns path to audio file."""
    if media.suffix.lower() == ".mp3":
        return media
    cmd = ["ffmpeg", "-y", "-i", str(media), "-vn",
           "-acodec", "libmp3lame", "-q:a", "2", str(dest)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dest


def group_turns(chunks: List[dict]) -> List[dict]:
    """Group chunks back into turns by parent_index (merge start/end)."""
    turns = {}
    for c in chunks:
        pid = c.get("parent_index")
        start = c.get("start_sec")
        end = c.get("end_sec")
        if pid not in turns:
            turns[pid] = {"index": pid, "speaker": c.get("speaker") or "Unknown",
                          "start_sec": start, "end_sec": end}
        else:
            t = turns[pid]
            if start is not None and (t["start_sec"] is None or start < t["start_sec"]):
                t["start_sec"] = start
            if end is not None and (t["end_sec"] is None or end > t["end_sec"]):
                t["end_sec"] = end
    return [turns[k] for k in sorted(turns, key=lambda x: (x is None, x))]


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name).strip("_") or "spk"


def _hhmmss(sec: int) -> str:
    s = int(sec)
    return f"{s // 60:02d}m{s % 60:02d}s"


def build_jobs(turns: List[dict], dur: float, outdir: Path) -> Tuple[List[tuple], int]:
    """Build list of (start, end, output_path) cut jobs."""
    outdir.mkdir(parents=True, exist_ok=True)
    jobs, skipped = [], 0
    for t in turns:
        start = t["start_sec"]
        end = t["end_sec"]
        if start is None or end is None or end > dur:
            end = dur
        if start is None or end is None or end <= start:
            skipped += 1
            continue
        name = f"{t['index']:02d}_{_safe(t['speaker'])}_{_hhmmss(start)}-{_hhmmss(end)}.mp3"
        jobs.append((start, end, outdir / name))
    return jobs, skipped


def cut_audio_copy(audio: Path, start: float, end: float, out: Path) -> None:
    """Cut audio segment using stream copy (fast, no re-encode)."""
    cmd = ["ffmpeg", "-y", "-ss", str(start), "-i", str(audio),
           "-t", str(end - start), "-c", "copy", str(out)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_media_split(media_path: str, chunks_json_path: str,
                    output_dir: str = "clips", workers: int = 8) -> dict:
    """Run the media splitter. Returns result dict for EventBus.

    Args:
        media_path: path to source video/audio
        chunks_json_path: path to .chunks.json from splitter
        output_dir: directory to write clips into
        workers: number of parallel ffmpeg processes

    Returns:
        {"clips_dir": str, "clips_made": int, "clips_failed": int, "clips_skipped": int}
    """
    # Validate tools
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"{tool} not found on PATH.")

    media = Path(media_path)
    if not media.exists():
        raise FileNotFoundError(f"Media not found: {media}")

    chunks_file = Path(chunks_json_path)
    if not chunks_file.exists():
        raise FileNotFoundError(f"Chunks JSON not found: {chunks_file}")

    dur = media_duration(media)
    if dur is None:
        raise RuntimeError(f"Could not read duration of {media} via ffprobe.")

    chunks = json.loads(chunks_file.read_text(encoding="utf-8"))
    turns = group_turns(chunks)
    outdir = Path(output_dir)

    # Extract audio if video
    audio = extract_audio(media, outdir / "_audio.mp3")

    # Build and execute cut jobs
    jobs, skipped = build_jobs(turns, dur, outdir)
    made, failed = 0, 0

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(cut_audio_copy, audio, s, e, o): o for s, e, o in jobs}
        for fut in as_completed(futs):
            try:
                fut.result()
                made += 1
            except Exception as err:
                failed += 1
                print(f"  clip failed: {futs[fut]} ({err})", flush=True)

    # Cleanup temp audio
    if audio != media and audio.exists():
        try:
            audio.unlink()
        except Exception:
            pass

    summary = f"Media {_hhmmss(int(dur))}. Cut {made} mp3 clips -> {outdir}/ ({skipped} skipped, {failed} failed)."
    print(summary, flush=True)

    return {
        "clips_dir": str(outdir),
        "clips_made": made,
        "clips_failed": failed,
        "clips_skipped": skipped,
    }
