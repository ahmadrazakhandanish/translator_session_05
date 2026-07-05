"""Drop-in GUI hook for the merge_export feature.

Call add_merge_buttons(parent, app_ctx) once from your existing gui.py,
after the window and AppContext (app_ctx) already exist, e.g.:

    from features.merge_export.gui_hook import add_merge_buttons
    add_merge_buttons(root, app_ctx)

`parent` is any tkinter widget the button row should be packed into
(e.g. your main window or an existing frame).
"""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from core import events


def add_merge_buttons(parent, app_ctx):
    frame = tk.Frame(parent)
    frame.pack(side="top", fill="x", padx=10, pady=8)

    tk.Label(frame, text="Translated chunks:").pack(side="left")

    def do_merge():
        folder = filedialog.askdirectory(title="Select folder with dubbed chunks")
        if not folder:
            return
        app_ctx.event_bus.publish(events.MERGE_REQUESTED, {"folder": folder})

    def do_merge_combine():
        folder = filedialog.askdirectory(title="Select folder with dubbed chunks")
        if not folder:
            return
        original = filedialog.askopenfilename(
            title="Select original video/audio to combine with",
            filetypes=[
                ("Media files", "*.mp4 *.mov *.mkv *.webm *.avi *.mp3 *.wav"),
                ("All files", "*.*"),
            ],
        )
        if not original:
            return
        app_ctx.event_bus.publish(events.MERGE_COMBINE_REQUESTED, {
            "folder": folder, "original_path": original,
        })

    ttk.Button(frame, text="Merge", command=do_merge).pack(side="left", padx=6)
    ttk.Button(frame, text="Merge & Combine to Video", command=do_merge_combine).pack(side="left", padx=6)

    def on_merge_done(data):
        messagebox.showinfo("Merge complete", f"Saved to:\n{data.get('out_path')}")

    def on_merge_failed(data):
        messagebox.showerror("Merge failed", data.get("error", "Unknown error"))

    def on_combine_done(data):
        messagebox.showinfo("Combine complete", f"Saved to:\n{data.get('out_path')}")

    def on_combine_failed(data):
        messagebox.showerror("Combine failed", data.get("error", "Unknown error"))

    app_ctx.event_bus.subscribe(events.MERGE_COMPLETED, on_merge_done)
    app_ctx.event_bus.subscribe(events.MERGE_FAILED, on_merge_failed)
    app_ctx.event_bus.subscribe(events.MERGE_COMBINE_COMPLETED, on_combine_done)
    app_ctx.event_bus.subscribe(events.MERGE_COMBINE_FAILED, on_combine_failed)

    return frame
