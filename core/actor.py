"""ChunkActor: per-chunk state machine for pipeline orchestration.
v4.2.0 Goal 3: Publishes CHUNK_STATE_CHANGED via EventBus on every transition.

States:
    PENDING    -> waiting to start
    UPLOADING  -> Stage 1 in progress
    POLLING    -> Stage 2 in progress
    DUBBED     -> Stage 2 succeeded (audio downloaded)
    VERIFIED   -> Output file confirmed on disk
    FAILED     -> Terminal failure (exhausted retries)
"""
import threading
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Optional, Callable, List, Any
from concurrent.futures import ThreadPoolExecutor, as_completed


class ChunkState(Enum):
    PENDING = auto()
    UPLOADING = auto()
    POLLING = auto()
    DUBBED = auto()
    VERIFIED = auto()
    FAILED = auto()


@dataclass
class ChunkActor:
    """Stateful actor representing one audio chunk moving through the pipeline."""
    index: int
    profile: str
    chunk_path: Path
    output_name: str
    state: ChunkState = ChunkState.PENDING
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    result: Optional[str] = None
    _on_state_change: Optional[Callable] = field(default=None, repr=False)
    _event_bus: Optional[Any] = field(default=None, repr=False)

    def transition(self, new_state: ChunkState, error: Optional[str] = None):
        """Move to a new state. Fires callback + EventBus event."""
        old_state = self.state
        self.state = new_state
        self.error = error

        # Fire local callback (for logging)
        if self._on_state_change is not None:
            self._on_state_change(self, old_state, new_state)

        # Fire EventBus event (for GUI/plugins to subscribe)
        if self._event_bus is not None:
            from core.events import CHUNK_STATE_CHANGED
            self._event_bus.publish(CHUNK_STATE_CHANGED, {
                "index": self.index,
                "profile": self.profile,
                "old_state": old_state.name,
                "new_state": new_state.name,
                "error": error,
                "retry_count": self.retry_count,
            })

    def run(self, run_stage1_fn, run_stage2_fn, storage, browser, job):
        """Execute the full lifecycle for this chunk. Handles retries internally.

        Args:
            run_stage1_fn: callable(profile, file_path, job, storage, browser) -> str
            run_stage2_fn: callable(profile, out_filename, storage, browser) -> str
            storage: IStorage adapter
            browser: IBrowser adapter
            job: JobConfig

        Returns:
            Final ChunkState after execution.
        """
        while self.retry_count <= self.max_retries:
            try:
                # Stage 1: Upload
                self.transition(ChunkState.UPLOADING)
                s1_result = run_stage1_fn(
                    self.profile, str(self.chunk_path), job, storage, browser
                )
                self.result = s1_result

                if "COMPLETED" not in s1_result.upper():
                    self.retry_count += 1
                    if self.retry_count > self.max_retries:
                        self.transition(ChunkState.FAILED, error=f"Stage 1 failed: {s1_result}")
                        return self.state
                    self.transition(ChunkState.PENDING, error=f"Retrying ({self.retry_count}/{self.max_retries})")
                    continue

                # Stage 2: Poll + Download
                self.transition(ChunkState.POLLING)
                s2_result = run_stage2_fn(
                    self.profile, self.output_name, storage, browser
                )
                self.result = s2_result

                if "COMPLETED" in s2_result.upper():
                    self.transition(ChunkState.DUBBED)
                    return self.state
                else:
                    self.retry_count += 1
                    if self.retry_count > self.max_retries:
                        self.transition(ChunkState.FAILED, error=f"Stage 2 failed: {s2_result}")
                        return self.state
                    self.transition(ChunkState.PENDING, error=f"Retrying ({self.retry_count}/{self.max_retries})")
                    continue

            except Exception as e:
                self.retry_count += 1
                if self.retry_count > self.max_retries:
                    self.transition(ChunkState.FAILED, error=str(e))
                    return self.state
                self.transition(ChunkState.PENDING, error=f"Error, retrying: {e}")
                continue

        self.transition(ChunkState.FAILED, error="Max retries exhausted")
        return self.state

    def verify(self, output_dir: Path) -> bool:
        """Check if the output file exists and is non-empty."""
        expected = output_dir / self.output_name
        if expected.exists() and expected.stat().st_size > 0:
            self.transition(ChunkState.VERIFIED)
            return True
        return False


class ActorPool:
    """Manages a pool of ChunkActors with controlled concurrency."""

    def __init__(self, actors: List[ChunkActor], max_workers: int = 2,
                 on_state_change: Optional[Callable] = None,
                 event_bus: Optional[Any] = None):
        self.actors = actors
        self.max_workers = max_workers
        self._on_state_change = on_state_change
        self._lock = threading.Lock()

        # Register callback and event_bus on each actor
        for actor in self.actors:
            if on_state_change:
                actor._on_state_change = on_state_change
            if event_bus:
                actor._event_bus = event_bus

    def run_all(self, run_stage1_fn, run_stage2_fn, storage, browser, job,
                check_interrupt_fn=None):
        """Execute all actors with bounded concurrency.

        Returns:
            List of ChunkActors (same objects, now with final states)
        """
        pending = list(self.actors)

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}
            for actor in pending:
                if check_interrupt_fn:
                    try:
                        check_interrupt_fn()
                    except Exception:
                        break
                fut = executor.submit(
                    actor.run, run_stage1_fn, run_stage2_fn, storage, browser, job
                )
                futures[fut] = actor

            for fut in as_completed(futures):
                actor = futures[fut]
                try:
                    fut.result()
                except Exception as e:
                    actor.transition(ChunkState.FAILED, error=f"Unhandled: {e}")

        return self.actors

    def verify_all(self, output_dir: Path) -> List[ChunkActor]:
        """Verify all DUBBED actors have output on disk.
        Returns list of actors that failed verification."""
        missing = []
        for actor in self.actors:
            if actor.state == ChunkState.DUBBED:
                if not actor.verify(output_dir):
                    missing.append(actor)
            elif actor.state != ChunkState.VERIFIED:
                missing.append(actor)
        return missing

    @property
    def summary(self) -> dict:
        """Return a state count summary."""
        counts = {s: 0 for s in ChunkState}
        for actor in self.actors:
            counts[actor.state] += 1
        return counts

    def __repr__(self):
        s = self.summary
        parts = [f"{state.name}={count}" for state, count in s.items() if count > 0]
        return f"ActorPool({', '.join(parts)})"
