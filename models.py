"""Pure data models. No I/O, no logic, no imports from other project modules."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict, Any
import threading


@dataclass
class JobConfig:
    """Language/speaker configuration for a dubbing job."""
    source: str
    target: str
    speaker: str
    desired_source: str = ""
    intermediate: str = ""
    proxy_reason: str = ""


@dataclass
class LedgerRecord:
    """A single entry in the state ledger."""
    profile: str
    phase: str
    status: str
    ts: float = 0.0
    error: Optional[str] = None
    file: Optional[str] = None
    audio_url: Optional[str] = None
    out: Optional[str] = None


@dataclass
class ChunkInfo:
    """Represents a single audio chunk to be processed."""
    index: int
    path: Path
    profile: str
    output_name: str


@dataclass
class RunContext:
    """Mutable shared context passed by reference through the pipeline.
    Every module reads/writes the same object. Zero copying."""
    job: Optional[JobConfig] = None
    chunks: List[ChunkInfo] = field(default_factory=list)
    ledger: Dict[tuple, Any] = field(default_factory=dict)
    output_dir: Optional[Path] = None
    batch_size: int = 2
    resume: bool = False
    stage2_only: bool = False
    do_verify: bool = True
    do_cleanup: bool = True
    headful: bool = False
    deep_url: Optional[str] = None
    results: List[str] = field(default_factory=list)
    retry_counter: int = 0
    _results_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)


@dataclass
class PipelineResult:
    """Summary of a pipeline run."""
    total: int = 0
    completed: int = 0
    failed: int = 0
    interrupted: bool = False
    missing_chunks: List[int] = field(default_factory=list)
