"""Preset manager: save and load language + speaker combinations.

Stores presets in presets.json at project root.
Each preset records: source language, target language, speaker/voice actor.
Auto-logs every successful run as a preset (deduped).
GUI can show a dropdown of saved presets so user doesn't retype.

JSON format:
{
  "presets": [
    {
      "name": "Hindi to English (Arjun)",
      "source": "Hindi (India)",
      "target": "English",
      "speaker": "Arjun",
      "uses": 5,
      "last_used": "2026-07-04T20:00:00"
    }
  ]
}
"""
import json
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime


PRESETS_FILE = Path(__file__).parent / "presets.json"


def _load() -> dict:
    """Load presets from disk."""
    if PRESETS_FILE.exists():
        try:
            data = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "presets" in data:
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {"presets": []}


def _save(data: dict) -> None:
    """Save presets to disk."""
    PRESETS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_presets() -> List[dict]:
    """Get all saved presets, sorted by most recently used."""
    data = _load()
    presets = data.get("presets", [])
    # Sort by last_used descending, then by uses descending
    presets.sort(key=lambda p: (p.get("last_used", ""), p.get("uses", 0)), reverse=True)
    return presets


def find_preset(source: str, target: str, speaker: str = "") -> Optional[dict]:
    """Find an existing preset matching source + target + speaker."""
    presets = get_presets()
    for p in presets:
        if p["source"] == source and p["target"] == target:
            if not speaker or p.get("speaker") == speaker:
                return p
    return None


def log_run(source: str, target: str, speaker: str, name: str = "") -> dict:
    """Log a successful run as a preset. Deduplicates by source+target+speaker.

    Args:
        source: source language (e.g. "Hindi (India)")
        target: target language (e.g. "English")
        speaker: voice actor name (e.g. "Arjun")
        name: optional custom name for the preset

    Returns:
        The preset dict (new or updated)
    """
    data = _load()
    presets = data.get("presets", [])
    now = datetime.now().isoformat(timespec="seconds")

    # Check if this combo already exists
    for p in presets:
        if p["source"] == source and p["target"] == target and p.get("speaker") == speaker:
            p["uses"] = p.get("uses", 0) + 1
            p["last_used"] = now
            if name:
                p["name"] = name
            _save(data)
            return p

    # Create new preset
    if not name:
        name = f"{source} -> {target} ({speaker})"
    preset = {
        "name": name,
        "source": source,
        "target": target,
        "speaker": speaker,
        "uses": 1,
        "last_used": now,
    }
    presets.append(preset)
    data["presets"] = presets
    _save(data)
    return preset


def delete_preset(source: str, target: str, speaker: str) -> bool:
    """Delete a preset by its source+target+speaker combo."""
    data = _load()
    presets = data.get("presets", [])
    before = len(presets)
    presets = [p for p in presets if not (
        p["source"] == source and p["target"] == target and p.get("speaker") == speaker
    )]
    if len(presets) < before:
        data["presets"] = presets
        _save(data)
        return True
    return False


def rename_preset(source: str, target: str, speaker: str, new_name: str) -> bool:
    """Rename an existing preset."""
    data = _load()
    for p in data.get("presets", []):
        if p["source"] == source and p["target"] == target and p.get("speaker") == speaker:
            p["name"] = new_name
            _save(data)
            return True
    return False


def get_preset_names() -> List[str]:
    """Get just the display names for a dropdown."""
    return [p["name"] for p in get_presets()]


def get_preset_by_name(name: str) -> Optional[dict]:
    """Look up a preset by its display name."""
    for p in get_presets():
        if p["name"] == name:
            return p
    return None


# --- CLI usage ---
if __name__ == "__main__":
    import sys
    presets = get_presets()
    if not presets:
        print("No presets saved yet. Run a dubbing job to auto-save one.")
        sys.exit(0)
    print(f"Saved presets ({len(presets)}):")
    for i, p in enumerate(presets, 1):
        print(f"  {i}. {p['name']}  (used {p.get('uses', 0)}x, last: {p.get('last_used', 'never')})")
