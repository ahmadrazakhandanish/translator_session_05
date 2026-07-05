"""Sanitizer logic: parse raw transcript .txt into structured speaker turns.

Input:  raw transcript .txt (timestamps + speaker labels + text)
Output: {stem}.clean.json (List[Turn] as dicts)
        {stem}.clean.txt (human-readable clean version)

Can be called standalone or via the SanitizerPlugin.
"""
import re
import json
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Tuple


# --- Patterns ---
UI_NOISE_PATTERNS = [
    "transcript options", "upgrade to unlock", "you get the first",
    "help us improve", "unlock the full transcript",
]
UI_NOISE_EXACT = {"upgrade"}

TIMESTAMP_RE = re.compile(r"^\s*(\d{1,2})[:;.](\d{2})\s*$")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")

COMMON_EN = {
    "the", "and", "is", "to", "of", "a", "in", "that", "it", "you", "i", "we", "they",
    "for", "on", "this", "so", "are", "was", "not", "but", "have", "with", "as", "at",
    "he", "she", "do", "don", "if", "or", "will", "can", "one", "because", "people",
    "your", "my", "business", "first", "impression", "think", "want", "more",
}


@dataclass
class Turn:
    index: int
    speaker: str
    start: str
    end: Optional[str]
    start_sec: int
    end_sec: Optional[int]
    lang: str
    text: str
    flags: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.flags


# --- Helpers ---

def normalize_ts(raw: str) -> Optional[str]:
    m = TIMESTAMP_RE.match(raw)
    if not m:
        return None
    mm, ss = int(m.group(1)), int(m.group(2))
    return f"{mm:02d}:{ss:02d}"


def ts_to_seconds(ts: str) -> int:
    mm, ss = ts.split(":")
    return int(mm) * 60 + int(ss)


def is_ui_noise(line: str) -> bool:
    low = line.strip().lower()
    if low in UI_NOISE_EXACT:
        return True
    return any(p in low for p in UI_NOISE_PATTERNS)


def is_timestamp(line: str) -> bool:
    return TIMESTAMP_RE.match(line) is not None


def looks_like_label(line: str) -> bool:
    s = line.strip()
    if not (0 < len(s) <= 25):
        return False
    if s[-1] in ".?!,":
        return False
    return bool(re.fullmatch(r"[^\s]+(?:\s[^\s]+)?", s)) and any(c.isalpha() for c in s)


def detect_lang(text: str) -> str:
    has_dev = bool(DEVANAGARI_RE.search(text))
    has_lat = bool(LATIN_WORD_RE.search(text))
    if has_dev and has_lat:
        return "mixed"
    if has_dev:
        return "hi"
    if has_lat:
        return "en"
    return "unknown"


def is_garbled(text: str) -> bool:
    latin = LATIN_WORD_RE.findall(text.lower())
    if len(latin) < 5:
        return False
    common_ratio = sum(1 for w in latin if w in COMMON_EN) / len(latin)
    novowel_ratio = sum(1 for w in latin if not re.search(r"[aeiou]", w)) / len(latin)
    return common_ratio < 0.06 and novowel_ratio > 0.35


# --- Core parsing ---

def parse_transcript(raw: str) -> List[Turn]:
    """Parse raw transcript text into a list of Turn objects."""
    lines = [ln.rstrip() for ln in raw.splitlines()]
    lines = [ln for ln in lines if ln.strip() and not is_ui_noise(ln)]
    ts_idx = [i for i, ln in enumerate(lines) if is_timestamp(ln)]
    turns = []
    last_speaker = "Unknown"

    for n, i in enumerate(ts_idx):
        speaker = last_speaker
        name = lines[i - 1] if i - 1 >= 0 else ""
        if looks_like_label(name) and not is_timestamp(name):
            speaker = name.strip()
            last_speaker = speaker

        text_start = i + 1
        if n + 1 < len(ts_idx):
            nxt = ts_idx[n + 1]
            label_span = 2 if (nxt - 2 >= 0 and len(lines[nxt - 2].strip()) == 1) else 1
            text_end = nxt - label_span
        else:
            text_end = len(lines)

        text = " ".join(lines[text_start:text_end]).strip()
        ts = normalize_ts(lines[i])
        turn = Turn(
            index=n, speaker=speaker, start=ts, end=None,
            start_sec=ts_to_seconds(ts), end_sec=None,
            lang=detect_lang(text), text=text,
        )
        if not text:
            turn.flags.append("empty")
        if is_garbled(text):
            turn.flags.append("garbled_or_encrypted")
        if speaker == "Unknown":
            turn.flags.append("no_speaker_label")
        turns.append(turn)

    # Fill in end times
    for k in range(len(turns) - 1):
        turns[k].end = turns[k + 1].start
        turns[k].end_sec = turns[k + 1].start_sec

    # Flag out-of-order timestamps
    for k in range(1, len(turns)):
        if turns[k].start_sec < turns[k - 1].start_sec:
            turns[k].flags.append("timestamp_out_of_order")

    return turns


def to_clean_txt(turns: List[Turn]) -> str:
    """Human-readable clean transcript."""
    out = []
    for t in (t for t in turns if t.ok):
        end = t.end or "END"
        out.append(f"[{t.start}-{end}] {t.speaker} ({t.lang}): {t.text}")
    return "\n".join(out)


def summarize(turns: List[Turn]) -> str:
    good = [t for t in turns if t.ok]
    bad = [t for t in turns if not t.ok]
    lines = [f"Parsed {len(turns)} turns: {len(good)} clean, {len(bad)} quarantined."]
    for t in bad:
        lines.append(f"  - turn {t.index} @ {t.start}: {', '.join(t.flags)}")
    return "\n".join(lines)


# --- Entry point ---

def run_sanitize(transcript_path: str, output_dir: Optional[str] = None) -> dict:
    """Run the sanitizer. Returns result dict for EventBus.

    Args:
        transcript_path: path to the raw .txt transcript
        output_dir: optional output directory (defaults to same dir as transcript)

    Returns:
        {"clean_json": str, "clean_txt": str, "turns": int, "clean": int, "quarantined": int}
    """
    file = Path(transcript_path)
    if not file.exists():
        raise FileNotFoundError(f"Transcript not found: {file}")

    raw = file.read_text(encoding="utf-8")
    turns = parse_transcript(raw)

    if output_dir:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = out_dir / "transcript"
    else:
        stem = file.with_suffix("")

    clean_json_path = Path(f"{stem}.clean.json")
    clean_txt_path = Path(f"{stem}.clean.txt")

    clean_json_path.write_text(
        json.dumps([asdict(t) for t in turns], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    clean_txt_path.write_text(to_clean_txt(turns), encoding="utf-8")

    good = [t for t in turns if t.ok]
    bad = [t for t in turns if not t.ok]

    print(summarize(turns), flush=True)

    return {
        "clean_json": str(clean_json_path),
        "clean_txt": str(clean_txt_path),
        "turns": len(turns),
        "clean": len(good),
        "quarantined": len(bad),
    }
