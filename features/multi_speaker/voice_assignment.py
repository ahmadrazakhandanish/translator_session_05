"""Voice assignment: map each speaker label to a voice actor from the catalog.

Provides:
  voices_for(job, catalog) -> list of available voice actors for the job's target language
  assign_voices_gui(parent, speakers, voice_options) -> {speaker: voice} via Tkinter dialog
  assign_voices_auto(speakers, voice_options) -> {speaker: voice} round-robin assignment

Catalog structure (speakers_scraped.json) is FLAT:
    { "English": ["Arjun", "Priya", ...], "Hindi": [...], ... }
"""
from typing import Dict, List, Optional

try:
    import tkinter as tk
    from tkinter import ttk, messagebox
except Exception:
    tk = None


def _norm(s: str) -> str:
    """Normalize a language name for fuzzy matching.

    'English (US)' -> 'english', 'Hindi (India)' -> 'hindi'
    """
    if not s:
        return ""
    s = s.lower().strip()
    if "(" in s:
        s = s.split("(", 1)[0].strip()
    return s


def voices_for(job, catalog: dict) -> List[str]:
    """Get available voice actors for the job's TARGET language.

    The catalog is flat: {language_name: [voice, voice, ...]}.
    We want the voices for the language we are dubbing INTO (job.target).

    Resolution order:
      1. Exact target match: catalog["English"]
      2. Fuzzy target match: "English (US)" -> "english"
      3. Empty list (caller decides fallback)
    """
    if not catalog:
        return []

    tgt = getattr(job, "target", "") or ""

    # 1. Exact match
    voices = catalog.get(tgt)
    if isinstance(voices, list) and voices:
        return list(voices)

    # 2. Fuzzy match (region-stripped, case-insensitive)
    ntgt = _norm(tgt)
    for lang, vs in catalog.items():
        if _norm(lang) == ntgt and isinstance(vs, list) and vs:
            return list(vs)

    # 3. Nested-structure safety net: {source: {target: [voices]}}
    #    (in case the catalog format ever changes)
    src = getattr(job, "source", "") or ""
    inner = catalog.get(src)
    if isinstance(inner, dict):
        v = inner.get(tgt)
        if isinstance(v, list) and v:
            return list(v)
        for cat_tgt, vs in inner.items():
            if _norm(cat_tgt) == ntgt and isinstance(vs, list) and vs:
                return list(vs)

    return []


def assign_voices_auto(speakers: Dict[str, list], voice_options: List[str]) -> Dict[str, str]:
    """Auto-assign voices round-robin. For headless/CLI use."""
    if not voice_options:
        return {sp: "Zephyr" for sp in speakers}
    assignment = {}
    for i, sp in enumerate(sorted(speakers.keys())):
        assignment[sp] = voice_options[i % len(voice_options)]
    return assignment


def assign_voices_gui(parent, speakers: Dict[str, list], voice_options: List[str],
                      default_voice: str = "") -> Optional[Dict[str, str]]:
    """Show a Tkinter dialog to assign a voice to each speaker."""
    if tk is None:
        return assign_voices_auto(speakers, voice_options)

    result = {"assignment": None}
    num_speakers = len(speakers)
    total_clips = sum(len(clips) for clips in speakers.values())

    win = tk.Toplevel(parent)
    win.title("Assign Voices to Speakers")
    win.grab_set()
    win.attributes("-topmost", True)
    win.resizable(True, True)

    win_height = min(280 + num_speakers * 60, 600)
    win.geometry(f"580x{win_height}")

    header = tk.Frame(win, bg="#f0f4f8")
    header.pack(fill="x", padx=0, pady=0)

    tk.Label(
        header,
        text=f"  {num_speakers} Speaker{'s' if num_speakers != 1 else ''} Detected",
        font=("TkDefaultFont", 13, "bold"),
        bg="#f0f4f8",
        anchor="w",
    ).pack(fill="x", padx=16, pady=(14, 2))

    tk.Label(
        header,
        text=f"  {total_clips} total clips | {len(voice_options)} voices available",
        font=("TkDefaultFont", 9),
        fg="#666666",
        bg="#f0f4f8",
        anchor="w",
    ).pack(fill="x", padx=16, pady=(0, 12))

    ttk.Separator(win, orient="horizontal").pack(fill="x")

    tk.Label(
        win,
        text="Assign a voice actor for each speaker below:",
        font=("TkDefaultFont", 9),
        fg="#444444",
        anchor="w",
    ).pack(fill="x", padx=18, pady=(12, 6))

    container = tk.Frame(win)
    container.pack(fill="both", expand=True, padx=12, pady=4)

    canvas = tk.Canvas(container, highlightthickness=0)
    scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
    frame = tk.Frame(canvas)
    frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    if num_speakers > 4:
        scrollbar.pack(side="right", fill="y")

    vars_map = {}  # speaker -> StringVar

    # Editable combobox with typeahead when there are many voices
    editable = len(voice_options) > 12

    for i, (sp, clips) in enumerate(sorted(speakers.items())):
        row = tk.Frame(frame, pady=6)
        row.pack(fill="x", padx=6)

        info_frame = tk.Frame(row)
        info_frame.pack(side="left", fill="x")

        tk.Label(
            info_frame,
            text=sp,
            font=("TkDefaultFont", 10, "bold"),
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            info_frame,
            text=f"{len(clips)} clip{'s' if len(clips) != 1 else ''}",
            font=("TkDefaultFont", 8),
            fg="#888888",
            anchor="w",
        ).pack(anchor="w")

        var = tk.StringVar(value=default_voice if default_voice in voice_options else
                           (voice_options[i % len(voice_options)] if voice_options else ""))
        box = ttk.Combobox(row, textvariable=var, values=voice_options, width=28,
                           state="normal" if editable else "readonly")
        box.pack(side="right", padx=(12, 6), pady=4)

        tk.Label(row, text="Voice:", font=("TkDefaultFont", 9)).pack(side="right")

        vars_map[sp] = var

        if editable:
            def _typeahead(event=None, combo=box, opts=voice_options):
                if event and event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
                    return
                txt = combo.get().lower()
                combo["values"] = [v for v in opts if txt in v.lower()] if txt else opts
            box.bind("<KeyRelease>", _typeahead)

        if i < num_speakers - 1:
            ttk.Separator(frame, orient="horizontal").pack(fill="x", padx=4, pady=2)

    ttk.Separator(win, orient="horizontal").pack(fill="x", pady=(8, 0))

    btn_frame = tk.Frame(win)
    btn_frame.pack(fill="x", padx=16, pady=14)

    def confirm():
        assignment = {}
        for sp, var in vars_map.items():
            v = var.get().strip()
            if not v:
                messagebox.showwarning("Missing Voice",
                                       f"Please select a voice for '{sp}'.", parent=win)
                return
            assignment[sp] = v
        result["assignment"] = assignment
        win.destroy()

    def cancel():
        result["assignment"] = None
        win.destroy()

    cancel_btn = ttk.Button(btn_frame, text="Cancel", command=cancel, width=10)
    cancel_btn.pack(side="left")

    confirm_btn = ttk.Button(btn_frame, text="Confirm Assignment", command=confirm, width=18)
    confirm_btn.pack(side="right")

    confirm_btn.focus_set()

    win.wait_window()
    return result["assignment"]
