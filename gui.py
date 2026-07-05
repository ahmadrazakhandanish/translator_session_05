"""Tkinter GUI for Maestra Voiceover Automation v4.2."""
import queue
import sys
import threading
import traceback
from pathlib import Path
from config import (
    DEFAULT_SEGMENT_SECONDS, MAX_SEGMENT_SECONDS, BATCH_SIZE,
    INTERRUPT, _trigger_interrupt,
)
from bootstrap import create_app, shutdown_app, reload_plugins
from core import events
from core.events import CHUNK_STATE_CHANGED
from features.merge_export.gui_hook import add_merge_buttons
from models import RunContext
from languages import ask_job_config
from profiles import build_pairs

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk, scrolledtext, simpledialog
except Exception:
    tk = None


# State -> color mapping for chunk indicators
_STATE_COLORS = {
    "PENDING": "#CCCCCC",
    "UPLOADING": "#FFD54F",
    "POLLING": "#FFB74D",
    "DUBBED": "#81C784",
    "VERIFIED": "#388E3C",
    "FAILED": "#E57373",
}


class _StdoutRedirector:
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(s)

    def flush(self):
        pass


# === Part Selection Dialog ================================================

def ask_part_selection(parent, parts_info, duration_sec, total_parts):
    """Show a proper dialog for selecting a video part.

    Args:
        parent: Tkinter parent window
        parts_info: list of dicts with 'part', 'label', 'duration_sec'
        duration_sec: total media duration
        total_parts: number of parts

    Returns:
        int (1-based part number) or None if cancelled
    """
    result = {"choice": None}

    win = tk.Toplevel(parent)
    win.title("Select Part to Process")
    win.grab_set()
    win.attributes("-topmost", True)
    win.geometry(f"450x{min(180 + total_parts * 32, 500)}")

    tk.Label(
        win,
        text=f"Video is {duration_sec/60:.1f} min ({total_parts} parts of up to 9 min each).\n"
             f"Select which part to transcribe and dub:",
        font=("TkDefaultFont", 10, "bold"),
        justify="left",
    ).pack(anchor="w", padx=14, pady=(12, 8))

    # Listbox with parts
    frame = ttk.Frame(win)
    frame.pack(fill="both", expand=True, padx=14, pady=4)

    scrollbar = ttk.Scrollbar(frame, orient="vertical")
    listbox = tk.Listbox(frame, height=min(total_parts, 12), font=("TkFixedFont", 10),
                         yscrollcommand=scrollbar.set, selectmode="single")
    scrollbar.config(command=listbox.yview)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    for p in parts_info:
        dur_min = p["duration_sec"] / 60
        listbox.insert("end", f"  {p['label']}  ({dur_min:.1f} min)")

    # Pre-select first item
    listbox.selection_set(0)

    def confirm():
        sel = listbox.curselection()
        if not sel:
            messagebox.showwarning("No selection", "Pick a part.", parent=win)
            return
        result["choice"] = sel[0] + 1  # 1-based
        win.destroy()

    def cancel():
        result["choice"] = None
        win.destroy()

    # Double-click to confirm
    listbox.bind("<Double-1>", lambda e: confirm())

    btn_frame = ttk.Frame(win)
    btn_frame.pack(fill="x", padx=14, pady=(6, 12))
    ttk.Button(btn_frame, text="Cancel", command=cancel).pack(side="left")
    ttk.Button(btn_frame, text="Select", command=confirm).pack(side="right")

    win.wait_window()
    return result["choice"]


# === Main App =============================================================

class MaestraApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Maestra Voiceover Automation v4.2")
        self.root.geometry("760x720")

        # Boot plugin architecture
        self.app_ctx, self.plugins = create_app(headless=True)
        self.media = self.app_ctx.get_adapter("media")

        self.input_file = tk.StringVar()
        self.chunk_length = tk.IntVar(value=DEFAULT_SEGMENT_SECONDS)
        self.stage_var = tk.StringVar(value="both")
        self.resume_var = tk.BooleanVar(value=False)
        self.cleanup_var = tk.BooleanVar(value=True)
        self.workers_var = tk.IntVar(value=BATCH_SIZE)
        self.mode_var = tk.StringVar(value="single")  # single or multi

        self.chunk_vars = {}
        self.chunk_paths = {}
        self.chunk_labels = {}
        self.log_queue = queue.Queue()
        self.worker = None

        self._build_ui()
        self._refresh_chunk_list(self.media.list_existing_chunks())
        self.root.after(120, self._drain_log)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Subscribe to chunk state changes for live GUI updates
        self.app_ctx.event_bus.subscribe(CHUNK_STATE_CHANGED, self._on_chunk_state_changed)

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}

        # --- Step 1: Source media ---
        top = ttk.LabelFrame(self.root, text="1. Source media")
        top.pack(fill="x", **pad)
        ttk.Entry(top, textvariable=self.input_file, width=70).pack(
            side="left", fill="x", expand=True, padx=6, pady=6)
        ttk.Button(top, text="Browse...", command=self._browse).pack(
            side="left", padx=6)

        # --- Step 1b: Mode selection ---
        self.mode_frame = ttk.LabelFrame(self.root, text="1b. Mode")
        self.mode_frame.pack(fill="x", **pad)
        ttk.Radiobutton(self.mode_frame, text="Single Speaker (standard dubbing)",
                        variable=self.mode_var, value="single",
                        command=self._on_mode_change).pack(side="left", padx=12, pady=6)
        ttk.Radiobutton(self.mode_frame, text="Multi Speaker (transcribe + per-voice dub)",
                        variable=self.mode_var, value="multi",
                        command=self._on_mode_change).pack(side="left", padx=12, pady=6)

        # --- Step 2: Cut into chunks (single-speaker only) ---
        self.mid_frame = ttk.LabelFrame(self.root, text="2. Cut into chunks")
        self.mid_frame.pack(fill="x", **pad)
        ttk.Label(self.mid_frame, text=f"Chunk length (1-{MAX_SEGMENT_SECONDS}s):").pack(
            side="left", padx=6, pady=6)
        ttk.Spinbox(self.mid_frame, from_=1, to=MAX_SEGMENT_SECONDS, width=6,
                    textvariable=self.chunk_length).pack(side="left", padx=6)
        ttk.Button(self.mid_frame, text="Cut chunks", command=self._cut_chunks).pack(
            side="left", padx=6)
        ttk.Button(self.mid_frame, text="Reuse existing",
                   command=lambda: self._refresh_chunk_list(self.media.list_existing_chunks())
                   ).pack(side="left", padx=6)

        # --- Step 3: Select chunks (single-speaker only) ---
        self.sel_frame = ttk.LabelFrame(self.root, text="3. Select chunks (tick to dub)")
        self.sel_frame.pack(fill="both", expand=True, **pad)

        bar = ttk.Frame(self.sel_frame)
        bar.pack(fill="x")
        ttk.Button(bar, text="Select all",
                   command=lambda: self._set_all(True)).pack(side="left", padx=4, pady=4)
        ttk.Button(bar, text="Clear all",
                   command=lambda: self._set_all(False)).pack(side="left", padx=4)
        self.count_label = ttk.Label(bar, text="0 chunks")
        self.count_label.pack(side="right", padx=8)

        canvas_frame = ttk.Frame(self.sel_frame)
        canvas_frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_frame, height=160)
        scroll = ttk.Scrollbar(canvas_frame, orient="vertical",
                               command=self.canvas.yview)
        self.check_frame = ttk.Frame(self.canvas)
        self.check_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.check_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # Status bar
        self.status_var = tk.StringVar(value="")
        tk.Label(self.sel_frame, textvariable=self.status_var, font=("TkDefaultFont", 9),
                 anchor="w").pack(fill="x", padx=6, pady=(0, 4))

        # --- Multi-speaker info panel (hidden by default) ---
        self.multi_frame = ttk.LabelFrame(self.root, text="Multi-Speaker Pipeline")
        self.multi_info = ttk.Label(
            self.multi_frame,
            text=(
                "Flow: Part split (if >9min) \u2192 Transcribe (screenapp) \u2192 "
                "Sanitize \u2192 Split \u2192 Cut clips \u2192 Assign voices \u2192 Dub\n\n"
                "Click \u25b6 Run to start the multi-speaker pipeline."
            ),
            wraplength=700, justify="left",
        )
        self.multi_info.pack(padx=12, pady=12, anchor="w")

        # --- Step 4: Options ---
        opt = ttk.LabelFrame(self.root, text="4. Options")
        opt.pack(fill="x", **pad)
        ttk.Radiobutton(opt, text="Start from scratch (Stage 1 + 2)",
                        variable=self.stage_var, value="both").pack(
            side="left", padx=6, pady=6)
        ttk.Radiobutton(opt, text="Skip to Stage 2",
                        variable=self.stage_var, value="stage2").pack(
            side="left", padx=6)
        ttk.Checkbutton(opt, text="Resume", variable=self.resume_var).pack(
            side="left", padx=12)
        ttk.Checkbutton(opt, text="Cleanup",
                        variable=self.cleanup_var).pack(side="left", padx=6)
        ttk.Label(opt, text="Workers:").pack(side="left", padx=(12, 2))
        ttk.Spinbox(opt, from_=1, to=8, width=3,
                    textvariable=self.workers_var).pack(side="left", padx=2)
        self.opt_frame = opt

        # --- Run bar ---
        run = ttk.Frame(self.root)
        run.pack(fill="x", **pad)
        self.run_btn = ttk.Button(run, text="\u25b6 Run", command=self._run)
        self.run_btn.pack(side="left", padx=6)
        ttk.Button(run, text="Stop safely", command=_trigger_interrupt).pack(
            side="left", padx=6)
        ttk.Button(run, text="Reload Plugins", command=self._reload_plugins).pack(
            side="left", padx=6)

        # --- Log ---
        logf = ttk.LabelFrame(self.root, text="Log")
        logf.pack(fill="both", expand=True, **pad)
        self.log = scrolledtext.ScrolledText(logf, height=10, state="disabled",
                                             wrap="word")
        self.log.pack(fill="both", expand=True, padx=4, pady=4)

    # === Mode switching ===================================================

    def _on_mode_change(self):
        mode = self.mode_var.get()
        pad = {"padx": 8, "pady": 4}

        if mode == "single":
            self.multi_frame.pack_forget()
            self.mid_frame.pack(fill="x", after=self.mode_frame, **pad)
            self.sel_frame.pack(fill="both", expand=True, after=self.mid_frame, **pad)
            self.opt_frame.pack(fill="x", after=self.sel_frame, **pad)
        else:
            self.mid_frame.pack_forget()
            self.sel_frame.pack_forget()
            self.opt_frame.pack_forget()
            self.multi_frame.pack(fill="both", expand=True, after=self.mode_frame, **pad)

    # === Chunk state handling =============================================

    def _on_chunk_state_changed(self, data):
        self.root.after(0, self._update_chunk_indicator, data)

    def _update_chunk_indicator(self, data):
        idx = data.get("index")
        new_state = data.get("new_state", "PENDING")
        color = _STATE_COLORS.get(new_state, "#CCCCCC")
        if idx in self.chunk_labels:
            self.chunk_labels[idx].config(bg=color)
        self._update_status_bar()

    def _update_status_bar(self):
        counts = {}
        for idx, lbl in self.chunk_labels.items():
            color = lbl.cget("bg")
            for state_name, state_color in _STATE_COLORS.items():
                if color == state_color:
                    counts[state_name] = counts.get(state_name, 0) + 1
                    break
        parts = [f"{count} {name.lower()}" for name, count in counts.items() if count > 0]
        self.status_var.set(" | ".join(parts) if parts else "")

    def _reload_plugins(self):
        if self.worker and self.worker.is_alive():
            messagebox.showwarning("Busy", "Cannot reload while a run is in progress.")
            return
        self.plugins = reload_plugins(self.app_ctx, self.plugins)
        self.app_ctx.event_bus.subscribe(CHUNK_STATE_CHANGED, self._on_chunk_state_changed)
        print(f"Plugins reloaded: {[p.name for p in self.plugins]}")

    # === File browsing ====================================================

    def _browse(self):
        path = filedialog.askopenfilename(
            title="Select the video/audio file to dub",
            filetypes=[
                ("Media files",
                 "*.mp4 *.mov *.avi *.mkv *.webm *.mp3 *.wav *.m4a *.aac *.flac *.ogg"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.input_file.set(path)

    # === Chunk operations (single-speaker) ================================

    def _cut_chunks(self):
        f = self.input_file.get().strip()
        if not f:
            messagebox.showwarning("No file", "Pick a media file first.")
            return
        if not self.media.is_available():
            messagebox.showerror("ffmpeg missing", "ffmpeg was not found on PATH.")
            return
        seg = max(1, min(MAX_SEGMENT_SECONDS, int(self.chunk_length.get())))

        def work():
            try:
                chunks = self.media.cut_into_chunks(Path(f), seg)
                self.root.after(0, lambda: self._refresh_chunk_list(chunks))
            except Exception as e:
                print(f"Cut failed: {e}")

        threading.Thread(target=work, daemon=True).start()

    def _refresh_chunk_list(self, chunks):
        for w in self.check_frame.winfo_children():
            w.destroy()
        self.chunk_vars.clear()
        self.chunk_paths.clear()
        self.chunk_labels.clear()

        cols = 8
        for i, p in enumerate(chunks):
            idx = int(p.stem)
            var = tk.BooleanVar(value=True)
            self.chunk_vars[idx] = var
            self.chunk_paths[idx] = p

            frame = tk.Frame(self.check_frame)
            frame.grid(row=i // cols, column=i % cols, sticky="w", padx=4, pady=2)

            cb = ttk.Checkbutton(frame, text=str(idx), variable=var,
                                 command=self._update_count)
            cb.pack(side="left")

            lbl = tk.Label(frame, text=" ", width=2, bg="#CCCCCC", relief="solid", bd=1)
            lbl.pack(side="left", padx=2)
            self.chunk_labels[idx] = lbl

        self._update_count()
        self.status_var.set("")

    def _set_all(self, value):
        for var in self.chunk_vars.values():
            var.set(value)
        self._update_count()

    def _update_count(self):
        total = len(self.chunk_vars)
        sel = sum(1 for v in self.chunk_vars.values() if v.get())
        self.count_label.config(text=f"{sel}/{total} selected")

    def _selected_chunks(self):
        return [self.chunk_paths[idx]
                for idx in sorted(self.chunk_vars)
                if self.chunk_vars[idx].get()]

    # === Run ==============================================================

    def _run(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Busy", "A run is already in progress.")
            return

        mode = self.mode_var.get()

        if mode == "multi":
            self._run_multi_speaker()
            return

        # --- Single-speaker flow (unchanged) ---
        selected = self._selected_chunks()
        if not selected:
            messagebox.showwarning("No chunks", "Tick at least one chunk to dub.")
            return
        pairs = build_pairs(selected)

        for lbl in self.chunk_labels.values():
            lbl.config(bg=_STATE_COLORS["PENDING"])
        self.status_var.set("")

        INTERRUPT.clear()
        job = ask_job_config(self.root)
        if job is None:
            print("Stage 0 cancelled - no languages selected.")
            self.run_btn.config(state="normal")
            return
        self.run_btn.config(state="disabled")

        workers = max(1, min(8, self.workers_var.get()))
        print(f"\nMapped {len(pairs)} chunk(s) -> profiles "
              f"{pairs[0][0]} .. {pairs[-1][0]} (workers={workers})")

        run_ctx = RunContext(
            job=job,
            batch_size=workers,
            resume=self.resume_var.get(),
            stage2_only=(self.stage_var.get() == "stage2"),
            do_verify=True,
            do_cleanup=self.cleanup_var.get(),
        )

        def work():
            old_stdout = sys.stdout
            sys.stdout = _StdoutRedirector(self.log_queue)
            try:
                from pipeline import run_pipeline
                run_pipeline(pairs, run_ctx, app_ctx=self.app_ctx)
                self.app_ctx.event_bus.publish(events.PIPELINE_COMPLETED, {
                    "message": f"{len(pairs)} chunk(s) processed."
                })
            except Exception as e:
                print(f"Pipeline error: {e}\n{traceback.format_exc()}")
                self.app_ctx.event_bus.publish(events.PIPELINE_INTERRUPTED, {})
            finally:
                sys.stdout = old_stdout
                self.root.after(0, lambda: self.run_btn.config(state="normal"))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    # === Multi-speaker flow ===============================================

    def _run_multi_speaker(self):
        """Full multi-speaker pipeline:
        part_splitter -> transcribe -> pretranslation -> voice assign -> dub."""
        f = self.input_file.get().strip()
        if not f:
            messagebox.showwarning("No file", "Pick a media file first.")
            return

        INTERRUPT.clear()
        self.run_btn.config(state="disabled")

        # --- Step 1: Part splitter (main thread) ---
        from features.part_splitter.logic import run_part_split

        try:
            result = run_part_split(media_path=f)
        except Exception as e:
            messagebox.showerror("Part Splitter Error", str(e))
            self.run_btn.config(state="normal")
            return

        audio_path = None

        if not result.get("needs_choice"):
            audio_path = result["audio_path"]
        else:
            # Use proper part selection dialog (Goal 6c)
            chosen = ask_part_selection(
                parent=self.root,
                parts_info=result["parts"],
                duration_sec=result["duration_sec"],
                total_parts=result["total_parts"],
            )
            if chosen is None:
                self.run_btn.config(state="normal")
                return

            try:
                part_result = run_part_split(
                    media_path=result["media_path"],
                    part_number=chosen,
                )
                audio_path = part_result["audio_path"]
            except Exception as e:
                messagebox.showerror("Part Extraction Error", str(e))
                self.run_btn.config(state="normal")
                return

        # --- Get job config (main thread) ---
        job = ask_job_config(self.root)
        if job is None:
            print("Multi-speaker cancelled - no languages selected.")
            self.run_btn.config(state="normal")
            return

        # Load speakers catalog for voice options
        import json
        catalog = {}
        try:
            with open("speakers_scraped.json", "r", encoding="utf-8") as cf:
                catalog = json.load(cf)
        except Exception:
            print("  WARNING: speakers_scraped.json not found, voice options may be limited.")

        # --- Steps 2-6: worker thread ---
        voice_event = threading.Event()
        voice_result = {"assignment": None}

        def work():
            old_stdout = sys.stdout
            sys.stdout = _StdoutRedirector(self.log_queue)
            try:
                print("\n=== Multi-Speaker Pipeline ===")
                print(f"  Input: {f}")
                print(f"  Audio: {audio_path}")
                print(f"  Job: {job.source} -> {job.target} (speaker: {job.speaker})")
                print("")
                print("  [1/6] Part split: DONE")

                # --- Step 2: Transcribe ---
                print("  [2/6] Transcribe: starting (screenapp.io)...", flush=True)
                from features.transcriber.logic import run_transcribe
                tr_result = run_transcribe(audio_path=audio_path)
                transcript_path = tr_result["transcript_path"]
                print(f"  [2/6] Transcribe: DONE -> {transcript_path}")

                # --- Steps 3-5: Pretranslation ---
                print("  [3-5/6] Pretranslation: starting...", flush=True)
                from features.pretranslation.logic import run_pretranslation
                pt_result = run_pretranslation(
                    transcript_path=transcript_path,
                    media_path=audio_path,
                )
                clips_dir = pt_result["clips_dir"]
                clips_made = pt_result["clips_made"]
                print(f"  [3-5/6] Pretranslation: DONE -> {clips_made} clips in {clips_dir}")

                # --- Step 6a: Detect speakers ---
                print("  [6/6] Detecting speakers...", flush=True)
                from features.multi_speaker.detection import detect_speakers
                speakers = detect_speakers(Path(clips_dir))

                if not speakers:
                    print("  ERROR: No speakers detected in clips. Aborting.")
                    return

                speaker_names = sorted(speakers.keys())
                clip_counts = {sp: len(clips) for sp, clips in speakers.items()}
                print(f"  Found {len(speakers)} speaker(s): "
                      + ", ".join(f"{sp} ({clip_counts[sp]} clips)" for sp in speaker_names))

                # --- Step 6b: Voice assignment (main thread) ---
                from features.multi_speaker.voice_assignment import voices_for, assign_voices_gui

                voice_options = voices_for(job, catalog)
                if not voice_options:
                    voice_options = [job.speaker] if job.speaker else ["Zephyr"]

                print(f"  Voice options: {len(voice_options)} available", flush=True)
                print("  Waiting for voice assignment...", flush=True)

                def _show_voice_dialog():
                    assignment = assign_voices_gui(
                        self.root, speakers, voice_options,
                        default_voice=job.speaker or "",
                    )
                    voice_result["assignment"] = assignment
                    voice_event.set()

                self.root.after(0, _show_voice_dialog)
                voice_event.wait()

                assignment = voice_result["assignment"]
                if assignment is None:
                    print("  Voice assignment cancelled. Aborting.")
                    return

                print("  Voice assignment:")
                for sp, voice in sorted(assignment.items()):
                    print(f"    {sp} -> {voice}")

                # --- Step 6c: Dub ---
                print("\n  Starting multi-speaker dubbing...", flush=True)
                from features.multi_speaker.logic import run_multi_speaker_dub

                storage = self.app_ctx.get_adapter("storage")
                browser = self.app_ctx.get_adapter("browser")

                dub_result = run_multi_speaker_dub(
                    clips_dir=clips_dir,
                    voice_assignment=assignment,
                    job=job,
                    max_workers=max(1, min(8, self.workers_var.get())),
                    storage=storage,
                    browser=browser,
                )

                completed = dub_result["completed"]
                failed = dub_result["failed"]
                total_clips = dub_result["total"]

                print(f"\n=== Multi-Speaker Pipeline COMPLETE ===")
                print(f"  {completed}/{total_clips} clips dubbed successfully")
                if failed > 0:
                    print(f"  {failed} failed")

                self.app_ctx.event_bus.publish(events.PIPELINE_COMPLETED, {
                    "message": f"Multi-speaker: {completed}/{total_clips} clips dubbed."
                })

            except Exception as e:
                print(f"\n  Multi-speaker error: {e}\n{traceback.format_exc()}")
                self.app_ctx.event_bus.publish(events.PIPELINE_INTERRUPTED, {})
            finally:
                sys.stdout = old_stdout
                self.root.after(0, lambda: self.run_btn.config(state="normal"))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    # === Utilities ========================================================

    def _drain_log(self):
        try:
            while True:
                s = self.log_queue.get_nowait()
                self.log.config(state="normal")
                self.log.insert("end", s)
                self.log.see("end")
                self.log.config(state="disabled")
        except queue.Empty:
            pass
        self.root.after(120, self._drain_log)

    def _on_close(self):
        shutdown_app(self.app_ctx, self.plugins)
        self.root.destroy()


def launch_gui():
    if tk is None:
        print("tkinter is unavailable; use CLI mode instead (see --help).")
        return
    root = tk.Tk()
    MaestraApp(root)
    root.mainloop()
