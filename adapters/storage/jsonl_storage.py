"""JSONL file-based storage adapter with event sourcing capabilities.
Implements IStorage port.

v4.2.1: Added replay_events(), read_all_events(), read_ledger_at(), undo_last().
The JSONL file is append-only (never overwritten). State is derived by replaying events.
This enables: time-travel debugging, audit trail, and undo.
"""
import json
import time
import threading
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from core.ports.storage import IStorage
from adapters.media.merge_adapter import FFmpegMergeAdapter



class JsonlStorage(IStorage):
    def __init__(self, ledger_path: Path):
        self._path = ledger_path
        self._lock = threading.Lock()

    # =======================================================================
    # IStorage interface (unchanged, backward compatible)
    # =======================================================================

    def read_ledger(self) -> Dict[Tuple[str, str], Any]:
        """Derive current state by replaying all events (last-write-wins per key)."""
        return self.replay_state(self.read_all_events())

    def record(self, profile: str, phase: str, status: str, **extra) -> None:
        """Append a new event to the ledger. Never overwrites."""
        rec = {"profile": profile, "phase": phase, "status": status, "ts": time.time()}
        rec.update(extra)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")

    def clear(self) -> None:
        """Delete the entire ledger file. Use with caution."""
        if self._path.exists():
            self._path.unlink()

    # =======================================================================
    # Event Sourcing extensions (v4.2.1)
    # =======================================================================

    def read_all_events(self) -> List[dict]:
        """Read ALL events from the ledger in chronological order.
        Returns the full history, no deduplication."""
        events = []
        if not self._path.exists():
            return events
        with self._path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except Exception:
                    continue
        return events

    @staticmethod
    def replay_state(events: List[dict]) -> Dict[Tuple[str, str], Any]:
        """Derive current state from a list of events.
        Last event for each (profile, phase) key wins.
        
        This is a pure function: given the same events, always produces the same state.
        Can be used standalone for testing or analysis.
        """
        state = {}
        for rec in events:
            try:
                key = (rec["profile"], rec["phase"])
                state[key] = rec
            except (KeyError, TypeError):
                continue
        return state

    def read_ledger_at(self, before_ts: float) -> Dict[Tuple[str, str], Any]:
        """Time-travel: derive state as it was at a given timestamp.
        Only includes events with ts <= before_ts.
        
        Usage:
            # What was the state 10 minutes ago?
            state = storage.read_ledger_at(time.time() - 600)
        """
        all_events = self.read_all_events()
        filtered = [e for e in all_events if e.get("ts", 0) <= before_ts]
        return self.replay_state(filtered)

    def undo_last(self, profile: str, phase: str) -> Optional[dict]:
        """Undo the last event for a (profile, phase) key by appending a 'reverted' event.
        Returns the reverted record, or None if no record exists for that key.
        
        This doesn't delete history. It appends a new event that marks the previous
        state as reverted. The derived state will show status='reverted'.
        """
        current = self.read_ledger()
        key = (profile, phase)
        if key not in current:
            return None
        old_rec = current[key]
        revert_rec = {
            "profile": profile,
            "phase": phase,
            "status": "reverted",
            "ts": time.time(),
            "reverted_status": old_rec.get("status"),
            "reverted_ts": old_rec.get("ts"),
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(revert_rec) + "\n")
        return revert_rec

    def event_count(self) -> int:
        """Return total number of events in the ledger."""
        return len(self.read_all_events())

    def history_for(self, profile: str, phase: Optional[str] = None) -> List[dict]:
        """Get full event history for a profile (optionally filtered by phase).
        Returns events in chronological order.
        
        Usage:
            # All events for HENG_10001
            storage.history_for("HENG_10001")
            # Only stage2 events for HENG_10001
            storage.history_for("HENG_10001", "stage2")
        """
        all_events = self.read_all_events()
        filtered = [e for e in all_events if e.get("profile") == profile]
        if phase is not None:
            filtered = [e for e in filtered if e.get("phase") == phase]
        return filtered
