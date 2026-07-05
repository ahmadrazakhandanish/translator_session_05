"""FFmpeg-based implementation of IMediaMerge.
Shells out to ffmpeg/ffprobe binaries directly via subprocess - no extra
dependency on whatever library your existing ffmpeg_adapter.py uses."""
import json
import subprocess
from pathlib import Path
from typing import List, Tuple

from core.ports.media_merge import IMediaMerge


class FFmpegMergeAdapter(IMediaMerge):
    def __init__(self, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe"):
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def _run(self, args: List[str]):
        result = subprocess.run(args, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed ({' '.join(args)}):\n{result.stderr[-2000:]}")
        return result

    def get_duration(self, path: Path) -> float:
        args = [
            self.ffprobe_bin, "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(path),
        ]
        result = subprocess.run(args, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffprobe failed on {path}:\n{result.stderr[-1000:]}")
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])

    def concat_sequential(self, file_paths: List[Path], out_path: Path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        list_file = out_path.parent / f"_concat_list_{out_path.stem}.txt"
        with open(list_file, "w", encoding="utf-8") as f:
            for fp in file_paths:
                f.write(f"file '{Path(fp).resolve().as_posix()}'\n")
        try:
            self._run([
                self.ffmpeg_bin, "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-c", "copy", str(out_path),
            ])
        finally:
            list_file.unlink(missing_ok=True)
        return out_path

    def build_timeline(self, placements: List[Tuple[float, Path]],
                        total_duration: float, out_path: Path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if not placements:
            self._run([
                self.ffmpeg_bin, "-y", "-f", "lavfi",
                "-i", "anullsrc=r=44100:cl=stereo",
                "-t", str(total_duration), str(out_path),
            ])
            return out_path

        inputs: List[str] = []
        filter_parts: List[str] = []
        for i, (start_s, clip_path) in enumerate(placements):
            inputs += ["-i", str(clip_path)]
            delay_ms = max(0, int(round(start_s * 1000)))
            filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms}[a{i}]")
        mix_inputs = "".join(f"[a{i}]" for i in range(len(placements)))
        filter_complex = (
            ";".join(filter_parts)
            + f";{mix_inputs}amix=inputs={len(placements)}:normalize=0[mixed]"
        )

        args = [
            self.ffmpeg_bin, "-y", *inputs,
            "-filter_complex", filter_complex,
            "-map", "[mixed]", "-t", str(total_duration),
            str(out_path),
        ]
        self._run(args)
        return out_path

    def mux_into_video(self, video_path: Path, audio_path: Path, out_path: Path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self._run([
            self.ffmpeg_bin, "-y",
            "-i", str(video_path), "-i", str(audio_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-shortest",
            str(out_path),
        ])
        return out_path
