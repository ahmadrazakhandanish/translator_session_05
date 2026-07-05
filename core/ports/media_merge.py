"""Port: audio/video merge & combine operations for translated chunks.
Separate from the existing media port (ffmpeg_adapter.py) so this feature
doesn't touch or depend on whatever that adapter already does."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Tuple


class IMediaMerge(ABC):
    @abstractmethod
    def get_duration(self, path: Path) -> float:
        """Return duration of an audio/video file in seconds."""
        ...

    @abstractmethod
    def concat_sequential(self, file_paths: List[Path], out_path: Path) -> Path:
        """Concatenate audio files back-to-back, in the given order."""
        ...

    @abstractmethod
    def build_timeline(self, placements: List[Tuple[float, Path]],
                        total_duration: float, out_path: Path) -> Path:
        """Place each (start_seconds, audio_path) clip onto a silent timeline
        of total_duration seconds."""
        ...

    @abstractmethod
    def mux_into_video(self, video_path: Path, audio_path: Path, out_path: Path) -> Path:
        """Attach/replace the audio track on the original video's picture track."""
        ...
