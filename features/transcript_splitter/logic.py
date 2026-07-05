"""Transcript Splitter logic: split turns >57s into translation-ready chunks.

Input:  .clean.json (List[Turn] dicts from sanitizer)
Output: .chunks.json (List[Chunk] dicts with speaker, timestamps, text, part info)

Modes:
  - "sentence": group by N sentences per chunk (default 4)
  - "duration": group by estimated duration <= 57s
"""
import re
import json
from pathlib import Path
from typing import List, Optional


MAX_CHUNK_SECONDS = 57
SENTENCES_PER_CHUNK = 4
SENTENCE_END_RE = re.compile(r"(?<=[.?!\u0964])\s+")  # includes Hindi danda


def split_into_sentences(text: str) -> List[str]:
    parts = SENTENCE_END_RE.split(text.strip())
    return [p.strip() for p in parts if p.strip()]


def duration(turn: dict) -> Optional[int]:
    if turn.get("start_sec") is None or turn.get("end_sec") is None:
        return None
    return turn["end_sec"] - turn["start_sec"]


def group_by_sentences(sentences: List[str], size: int) -> List[str]:
    return [" ".join(sentences[i:i + size]) for i in range(0, len(sentences), size)]


def group_by_duration(sentences: List[str], turn_seconds: int, cap: int) -> List[str]:
    total_chars = sum(len(s) for s in sentences) or 1
    sec_per_char = turn_seconds / total_chars
    chunks, cur, cur_sec = [], [], 0.0
    for s in sentences:
        s_sec = len(s) * sec_per_char
        if cur and cur_sec + s_sec > cap:
            chunks.append(" ".join(cur))
            cur, cur_sec = [], 0.0
        cur.append(s)
        cur_sec += s_sec
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def split_turns(turns: List[dict], mode: str) -> List[dict]:
    """Split long turns into chunks."""
    chunks = []
    for turn in turns:
        dur = duration(turn)
        text = turn.get("text", "")
        if dur is not None and dur <= MAX_CHUNK_SECONDS:
            chunks.append(_chunk(turn, text, 1, 1))
            continue
        sentences = split_into_sentences(text)
        if not sentences:
            chunks.append(_chunk(turn, text, 1, 1))
            continue
        if mode == "duration" and dur is not None:
            groups = group_by_duration(sentences, dur, MAX_CHUNK_SECONDS)
        else:
            groups = group_by_sentences(sentences, SENTENCES_PER_CHUNK)
        for idx, group in enumerate(groups, start=1):
            chunks.append(_chunk(turn, group, idx, len(groups)))
    return chunks


def _chunk(turn: dict, text: str, part: int, of: int) -> dict:
    return {
        "parent_index": turn.get("index"),
        "speaker": turn.get("speaker"),
        "start": turn.get("start"),
        "end": turn.get("end"),
        "start_sec": turn.get("start_sec"),
        "end_sec": turn.get("end_sec"),
        "lang": turn.get("lang"),
        "part": part,
        "of_parts": of,
        "text": text,
    }


def run_split(clean_json_path: str, output_path: Optional[str] = None, mode: str = "sentence") -> dict:
    """Run the splitter. Returns result dict for EventBus.

    Args:
        clean_json_path: path to .clean.json from sanitizer
        output_path: optional output .chunks.json path
        mode: "sentence" or "duration"

    Returns:
        {"chunks_json": str, "total_turns": int, "total_chunks": int, "split_count": int}
    """
    file = Path(clean_json_path)
    if not file.exists():
        raise FileNotFoundError(f"Clean JSON not found: {file}")

    turns = json.loads(file.read_text(encoding="utf-8"))
    # Filter to only clean turns (no flags)
    clean_turns = [t for t in turns if not t.get("flags")]
    chunks = split_turns(clean_turns, mode)

    if output_path:
        out = Path(output_path)
    else:
        stem = file.with_suffix("").with_suffix("")  # remove .clean.json
        out = Path(f"{stem}.chunks.json")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    split_count = sum(1 for c in chunks if c["of_parts"] > 1)
    summary = f"[{mode}] {len(clean_turns)} turns -> {len(chunks)} chunks ({split_count} from split long turns)."
    print(summary, flush=True)

    return {
        "chunks_json": str(out),
        "total_turns": len(clean_turns),
        "total_chunks": len(chunks),
        "split_count": split_count,
    }
