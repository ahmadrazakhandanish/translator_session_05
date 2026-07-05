"""FFmpeg-based media adapter. Implements IMedia port."""
import subprocess
from pathlib import Path
from typing import List
from core.ports.media import IMedia

CHUNKS_DIR = Path("chunks")
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


class FfmpegAdapter(IMedia):
    def __init__(self, chunks_dir: Path = CHUNKS_DIR):
        self._chunks_dir = chunks_dir

    def is_available(self) -> bool:
        try:
            subprocess.run(["ffmpeg", "-version"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)
            return True
        except Exception:
            return False

    def cut_into_chunks(self, input_file: Path, segment_seconds: int) -> List[Path]:
        audio_file = input_file
        suffix = Path(input_file).suffix.lower()
        if suffix in VIDEO_EXTS:
            audio_file = self._extract_audio(input_file)

        self._chunks_dir.mkdir(parents=True, exist_ok=True)
        for old in self._chunks_dir.glob("*.mp3"):
            try:
                old.unlink()
            except Exception:
                pass

        pattern = str(self._chunks_dir / "%d.mp3")
        cmd = [
            "ffmpeg", "-y", "-i", str(audio_file),
            "-vn", "-acodec", "libmp3lame", "-q:a", "2",
            "-f", "segment",
            "-segment_time", str(segment_seconds),
            "-segment_start_number", "1",
            "-reset_timestamps", "1",
            pattern,
        ]
        print(f"Cutting audio into <= {segment_seconds}s chunks...")
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        chunks = sorted(
            [p for p in self._chunks_dir.glob("*.mp3") if p.stem.isdigit()],
            key=lambda p: int(p.stem),
        )
        print(f"Created {len(chunks)} chunk(s)")
        return chunks

    def list_existing_chunks(self) -> List[Path]:
        if not self._chunks_dir.exists():
            return []
        return sorted(
            [p for p in self._chunks_dir.glob("*.mp3") if p.stem.isdigit()],
            key=lambda p: int(p.stem),
        )

    def _extract_audio(self, video_path: Path) -> Path:
        out = Path(video_path).with_suffix(".extracted_audio.mp3")
        cmd = ["ffmpeg", "-y", "-i", str(video_path), "-vn",
               "-acodec", "libmp3lame", "-q:a", "2", str(out)]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return out
