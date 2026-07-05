"""Language catalog, proxy map, deep-link URLs, and language selection UI."""
import json
import sys
import re
import difflib
from pathlib import Path
from config import (
    DEFAULT_TIMEOUT_MS, SOURCE_LANGUAGE_OPTION_TEXT,
    TARGET_LANGUAGE_OPTION_TEXT, log,
)
from models import JobConfig  # canonical definition lives in models.py
from presets import get_presets, get_preset_by_name, log_run

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except Exception:
    tk = None

LANGUAGES_CONFIG_PATH = Path("languages.json")
PROXY_CONFIG_PATH = Path("proxy_map.json")

BASE_URL = "https://app.maestra.ai/voiceover-trial"

# ===========================================================================
# Deep-link language map (75 languages with BCP-47 locale codes)
# ===========================================================================
LANG_MAP = {
    "afrikaans": {"spoken": "af-ZA", "targets": {"south africa": "af-ZA"}},
    "albanian": {"spoken": "sq-AL", "targets": {"albania": "sq-AL"}},
    "amharic": {"spoken": "am-ET", "targets": {"ethiopia": "am-ET"}},
    "arabic": {"spoken": "ar-SA", "targets": {"saudi arabia": "ar-SA", "uae": "ar-AE", "egypt": "ar-EG"}},
    "armenian": {"spoken": "hy-AM", "targets": {"armenia": "hy-AM"}},
    "azerbaijani": {"spoken": "az-AZ", "targets": {"azerbaijan": "az-AZ"}},
    "basque": {"spoken": "eu-ES", "targets": {"spain": "eu-ES"}},
    "bengali": {"spoken": "bn-BD", "targets": {"bangladesh": "bn-BD", "india": "bn-IN"}},
    "bosnian": {"spoken": "bs-BA", "targets": {"bosnia": "bs-BA"}},
    "bulgarian": {"spoken": "bg-BG", "targets": {"bulgaria": "bg-BG"}},
    "burmese": {"spoken": "my-MM", "targets": {"myanmar": "my-MM"}},
    "catalan": {"spoken": "ca-ES", "targets": {"spain": "ca-ES"}},
    "chinese": {"spoken": "zh-CN", "targets": {"simplified": "zh-CN", "traditional": "zh-TW", "hong kong": "zh-HK"}},
    "croatian": {"spoken": "hr-HR", "targets": {"croatia": "hr-HR"}},
    "czech": {"spoken": "cs-CZ", "targets": {"czech republic": "cs-CZ"}},
    "danish": {"spoken": "da-DK", "targets": {"denmark": "da-DK"}},
    "dutch": {"spoken": "nl-NL", "targets": {"netherlands": "nl-NL", "belgium": "nl-BE"}},
    "english": {"spoken": "en-US", "targets": {"us": "en-US", "uk": "en-GB", "australia": "en-AU", "canada": "en-CA", "india": "en-IN"}},
    "estonian": {"spoken": "et-EE", "targets": {"estonia": "et-EE"}},
    "filipino": {"spoken": "tl-PH", "targets": {"philippines": "tl-PH"}},
    "finnish": {"spoken": "fi-FI", "targets": {"finland": "fi-FI"}},
    "french": {"spoken": "fr-FR", "targets": {"france": "fr-FR", "canada": "fr-CA", "belgium": "fr-BE"}},
    "galician": {"spoken": "gl-ES", "targets": {"spain": "gl-ES"}},
    "georgian": {"spoken": "ka-GE", "targets": {"georgia": "ka-GE"}},
    "german": {"spoken": "de-DE", "targets": {"germany": "de-DE", "austria": "de-AT", "switzerland": "de-CH"}},
    "greek": {"spoken": "el-GR", "targets": {"greece": "el-GR"}},
    "gujarati": {"spoken": "gu-IN", "targets": {"india": "gu-IN"}},
    "hebrew": {"spoken": "he-IL", "targets": {"israel": "he-IL"}},
    "hindi": {"spoken": "hi-IN", "targets": {"india": "hi-IN"}},
    "hungarian": {"spoken": "hu-HU", "targets": {"hungary": "hu-HU"}},
    "icelandic": {"spoken": "is-IS", "targets": {"iceland": "is-IS"}},
    "indonesian": {"spoken": "id-ID", "targets": {"indonesia": "id-ID"}},
    "irish": {"spoken": "ga-IE", "targets": {"ireland": "ga-IE"}},
    "italian": {"spoken": "it-IT", "targets": {"italy": "it-IT"}},
    "japanese": {"spoken": "ja-JP", "targets": {"japan": "ja-JP"}},
    "javanese": {"spoken": "jv-ID", "targets": {"indonesia": "jv-ID"}},
    "kannada": {"spoken": "kn-IN", "targets": {"india": "kn-IN"}},
    "kazakh": {"spoken": "kk-KZ", "targets": {"kazakhstan": "kk-KZ"}},
    "khmer": {"spoken": "km-KH", "targets": {"cambodia": "km-KH"}},
    "korean": {"spoken": "ko-KR", "targets": {"south korea": "ko-KR"}},
    "lao": {"spoken": "lo-LA", "targets": {"laos": "lo-LA"}},
    "latvian": {"spoken": "lv-LV", "targets": {"latvia": "lv-LV"}},
    "lithuanian": {"spoken": "lt-LT", "targets": {"lithuania": "lt-LT"}},
    "macedonian": {"spoken": "mk-MK", "targets": {"north macedonia": "mk-MK"}},
    "malay": {"spoken": "ms-MY", "targets": {"malaysia": "ms-MY"}},
    "malayalam": {"spoken": "ml-IN", "targets": {"india": "ml-IN"}},
    "maltese": {"spoken": "mt-MT", "targets": {"malta": "mt-MT"}},
    "marathi": {"spoken": "mr-IN", "targets": {"india": "mr-IN"}},
    "mongolian": {"spoken": "mn-MN", "targets": {"mongolia": "mn-MN"}},
    "nepali": {"spoken": "ne-NP", "targets": {"nepal": "ne-NP"}},
    "norwegian": {"spoken": "no-NO", "targets": {"norway": "no-NO"}},
    "persian": {"spoken": "fa-IR", "targets": {"iran": "fa-IR"}},
    "polish": {"spoken": "pl-PL", "targets": {"poland": "pl-PL"}},
    "portuguese": {"spoken": "pt-BR", "targets": {"brazil": "pt-BR", "portugal": "pt-PT"}},
    "punjabi": {"spoken": "pa-IN", "targets": {"india": "pa-IN"}},
    "romanian": {"spoken": "ro-RO", "targets": {"romania": "ro-RO"}},
    "russian": {"spoken": "ru-RU", "targets": {"russia": "ru-RU"}},
    "serbian": {"spoken": "sr-RS", "targets": {"serbia": "sr-RS"}},
    "sinhala": {"spoken": "si-LK", "targets": {"sri lanka": "si-LK"}},
    "slovak": {"spoken": "sk-SK", "targets": {"slovakia": "sk-SK"}},
    "slovenian": {"spoken": "sl-SI", "targets": {"slovenia": "sl-SI"}},
    "somali": {"spoken": "so-SO", "targets": {"somalia": "so-SO"}},
    "spanish": {"spoken": "es-ES", "targets": {"spain": "es-ES", "mexico": "es-MX", "us": "es-US"}},
    "swahili": {"spoken": "sw-KE", "targets": {"kenya": "sw-KE", "tanzania": "sw-TZ"}},
    "swedish": {"spoken": "sv-SE", "targets": {"sweden": "sv-SE"}},
    "tamil": {"spoken": "ta-IN", "targets": {"india": "ta-IN", "sri lanka": "ta-LK"}},
    "telugu": {"spoken": "te-IN", "targets": {"india": "te-IN"}},
    "thai": {"spoken": "th-TH", "targets": {"thailand": "th-TH"}},
    "turkish": {"spoken": "tr-TR", "targets": {"turkey": "tr-TR"}},
    "ukrainian": {"spoken": "uk-UA", "targets": {"ukraine": "uk-UA"}},
    "urdu": {"spoken": "ur-PK", "targets": {"pakistan": "ur-PK", "india": "ur-IN"}},
    "uzbek": {"spoken": "uz-UZ", "targets": {"uzbekistan": "uz-UZ"}},
    "vietnamese": {"spoken": "vi-VN", "targets": {"vietnam": "vi-VN"}},
    "welsh": {"spoken": "cy-GB", "targets": {"uk": "cy-GB"}},
    "zulu": {"spoken": "zu-ZA", "targets": {"south africa": "zu-ZA"}},
}


# ===========================================================================
# Deep-link resolution helpers
# ===========================================================================
def _resolve_lang(name):
    key = name.strip().lower()
    if key in LANG_MAP:
        return key
    base = re.sub(r"\s*\(.*", "", key).strip()
    if base in LANG_MAP:
        return base
    for k in LANG_MAP:
        if k.startswith(base) or base.startswith(k):
            return k
    hit = difflib.get_close_matches(base, list(LANG_MAP.keys()), n=1, cutoff=0.6)
    return hit[0] if hit else None


def _get_spoken_code(name):
    key = _resolve_lang(name)
    return LANG_MAP[key]["spoken"] if key else None


def _get_target_code(name):
    key = _resolve_lang(name)
    if not key:
        return None
    targets = LANG_MAP[key]["targets"]
    if len(targets) == 1:
        return list(targets.values())[0]
    hint = re.sub(r".*\(", "", name.lower()).replace(")", "").strip()
    for region, code in targets.items():
        if hint in region or region in hint:
            return code
    return list(targets.values())[0]


def build_deep_url(source_name, target_name):
    """Build a deep-link URL that skips the language picker entirely.
    Returns None if either language can't be resolved."""
    s = _get_spoken_code(source_name)
    t = _get_target_code(target_name)
    if not s or not t:
        return None
    return BASE_URL + "?lang=" + s + "&targetlang=" + t


# ===========================================================================
# Catalog / proxy map loading
# ===========================================================================
def load_catalog():
    if not LANGUAGES_CONFIG_PATH.exists():
        print(f"ERROR: {LANGUAGES_CONFIG_PATH} not found.")
        sys.exit(1)
    try:
        raw = json.loads(LANGUAGES_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"ERROR: could not parse {LANGUAGES_CONFIG_PATH}: {e}")
        sys.exit(1)
    catalog = {k: v for k, v in raw.items() if isinstance(v, dict)}
    if not catalog:
        print(f"ERROR: {LANGUAGES_CONFIG_PATH} has no usable entries.")
        sys.exit(1)
    return catalog


def load_proxy_map():
    if not PROXY_CONFIG_PATH.exists():
        return {}
    try:
        raw = json.loads(PROXY_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print("WARNING: could not parse " + str(PROXY_CONFIG_PATH) + ": " + str(e))
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, dict)}


def ask_job_config(parent=None):
    catalog = load_catalog()
    proxy_map = load_proxy_map()
    if tk is None:
        s = next(iter(catalog))
        t = next(iter(catalog[s]))
        return JobConfig(s, t, catalog[s][t][0], s, "", "")
    owns = False
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()
        owns = True
    win = tk.Toplevel(parent)
    win.title("Stage 0 - Languages and speaker")
    win.geometry("560x420")
    win.grab_set()
    result = {"job": None}
    mode_var = tk.StringVar(value="normal")
    src_var = tk.StringVar()
    tgt_var = tk.StringVar()
    spk_var = tk.StringVar()
    preset_var = tk.StringVar()

    presets = get_presets()
    preset_frame = tk.Frame(win)
    preset_frame.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 2))
    tk.Label(preset_frame, text="Preset:").pack(side="left")
    preset_box = ttk.Combobox(
        preset_frame, textvariable=preset_var,
        values=[p["name"] for p in presets], width=44, state="readonly",
    )
    preset_box.pack(side="left", padx=6)

    mode_frame = tk.Frame(win)
    mode_frame.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(6, 2))
    tk.Label(mode_frame, text="Source mode:").pack(side="left")
    tk.Radiobutton(mode_frame, text="Normal", variable=mode_var, value="normal").pack(side="left", padx=4)
    tk.Radiobutton(mode_frame, text="Proxy (weak source)", variable=mode_var, value="proxy").pack(side="left", padx=4)

    tk.Label(win, text="Spoken language").grid(row=2, column=0, sticky="w", padx=10, pady=8)
    src_box = ttk.Combobox(win, textvariable=src_var, values=list(catalog.keys()), width=34)
    src_box.grid(row=2, column=1, padx=10, pady=8)
    tk.Label(win, text="Target language").grid(row=3, column=0, sticky="w", padx=10, pady=8)
    tgt_box = ttk.Combobox(win, textvariable=tgt_var, values=[], width=34)
    tgt_box.grid(row=3, column=1, padx=10, pady=8)
    tk.Label(win, text="Speaker").grid(row=4, column=0, sticky="w", padx=10, pady=8)
    spk_box = ttk.Combobox(win, textvariable=spk_var, values=[], width=34)
    spk_box.grid(row=4, column=1, padx=10, pady=8)

    info_var = tk.StringVar(value="")
    tk.Label(win, textvariable=info_var, fg="#555555", wraplength=520, justify="left").grid(
        row=5, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 6))

    def on_preset(_=None):
        p = get_preset_by_name(preset_var.get())
        if not p:
            return
        # A preset always implies "normal" mode (proxy presets aren't tracked
        # separately here since proxy source isn't part of the saved combo).
        mode_var.set("normal")
        src_box["values"] = source_values()
        src_var.set(p["source"])
        on_src()
        tgt_var.set(p["target"])
        on_tgt()
        spk_var.set(p["speaker"])
    preset_box.bind("<<ComboboxSelected>>", on_preset)

    def cascade_source():
        if mode_var.get() == "proxy":
            return next(iter(catalog))
        return src_var.get()

    def source_values():
        if mode_var.get() == "proxy":
            return list(proxy_map.keys())
        return list(catalog.keys())

    def refresh_info():
        if mode_var.get() == "proxy":
            info = proxy_map.get(src_var.get())
            if info:
                info_var.set(src_var.get() + " -> via " + info.get("proxy", "?") + " -> "
                             + info.get("intermediate", "English") + "  |  " + info.get("reason", ""))
            else:
                info_var.set("Pick a weak source language; it routes through a proxy then English.")
        else:
            info_var.set("")

    def on_mode(*_):
        src_box["values"] = source_values()
        src_var.set("")
        tgt_var.set("")
        spk_var.set("")
        tgt_box["values"] = []
        spk_box["values"] = []
        refresh_info()
    mode_var.trace_add("write", on_mode)

    def on_src(_=None):
        cs = cascade_source()
        tgt_box["values"] = list(catalog.get(cs, {}).keys())
        tgt_var.set("")
        spk_box["values"] = []
        spk_var.set("")
        refresh_info()

    def on_tgt(_=None):
        cs = cascade_source()
        spk_box["values"] = catalog.get(cs, {}).get(tgt_var.get(), [])
        spk_var.set("")
    src_box.bind("<<ComboboxSelected>>", on_src)
    tgt_box.bind("<<ComboboxSelected>>", on_tgt)

    def _typeahead(combo, getter):
        def _f(event=None):
            if event is not None and event.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Left", "Right"):
                return
            txt = combo.get().lower()
            vals = getter()
            combo["values"] = [v for v in vals if txt in v.lower()] if txt else list(vals)
            try:
                combo.icursor("end")
            except Exception:
                pass
        combo.bind("<KeyRelease>", _f)
    _typeahead(src_box, source_values)
    _typeahead(tgt_box, lambda: list(catalog.get(cascade_source(), {}).keys()))
    _typeahead(spk_box, lambda: catalog.get(cascade_source(), {}).get(tgt_var.get(), []))

    def confirm():
        cs = cascade_source()
        t = tgt_var.get()
        k = spk_var.get()
        if mode_var.get() == "proxy":
            weak = src_var.get()
            if weak not in proxy_map:
                messagebox.showwarning("Invalid", "Pick a valid weak source from the Proxy list.")
                return
            if t not in catalog.get(cs, {}) or k not in catalog.get(cs, {}).get(t, []):
                messagebox.showwarning("Invalid", "Pick valid target and speaker from the lists.")
                return
            info = proxy_map.get(weak, {})
            result["job"] = JobConfig(info.get("proxy", ""), t, k, weak,
                                      info.get("intermediate", "English"), info.get("reason", ""))
        else:
            if cs not in catalog or t not in catalog.get(cs, {}) or k not in catalog.get(cs, {}).get(t, []):
                messagebox.showwarning("Invalid", "Pick valid source, target and speaker from the lists.")
                return
            result["job"] = JobConfig(cs, t, k, cs, "", "")
        # Auto-save/update this combo as a preset so it shows up next time.
        try:
            log_run(cs, t, k)
        except Exception:
            pass
        win.destroy()

    def cancel():
        result["job"] = None
        win.destroy()
    ttk.Button(win, text="Cancel", command=cancel).grid(row=6, column=0, sticky="w", padx=10, pady=14)
    ttk.Button(win, text="Confirm", command=confirm).grid(row=6, column=1, sticky="e", padx=10, pady=14)
    win.wait_window()
    if owns:
        parent.destroy()
    return result["job"]


def resolve_cli_job(args):
    catalog = load_catalog()

    preset_name = getattr(args, "preset", None)
    if preset_name:
        p = get_preset_by_name(preset_name)
        if not p:
            names = [x["name"] for x in get_presets()]
            print(f"ERROR: preset '{preset_name}' not found. Saved presets: {names or '(none yet)'}")
            sys.exit(1)
        src, tgt, spk = p["source"], p["target"], p["speaker"]
        if src not in catalog:
            print(f"ERROR: preset source '{src}' not in config. Options: {list(catalog.keys())}")
            sys.exit(1)
        if tgt not in catalog[src]:
            print(f"ERROR: preset target '{tgt}' invalid for {src}. Options: {list(catalog[src].keys())}")
            sys.exit(1)
        if spk not in catalog[src][tgt]:
            print(f"ERROR: preset speaker '{spk}' invalid for {src}->{tgt}. Options: {catalog[src][tgt]}")
            sys.exit(1)
        log_run(src, tgt, spk, name=preset_name)
        return JobConfig(src, tgt, spk)

    src = getattr(args, "source", None) or next(iter(catalog))
    if src not in catalog:
        print(f"ERROR: source '{src}' not in config. Options: {list(catalog.keys())}")
        sys.exit(1)
    tgt = getattr(args, "target", None) or next(iter(catalog[src]))
    if tgt not in catalog[src]:
        print(f"ERROR: target '{tgt}' invalid for {src}. Options: {list(catalog[src].keys())}")
        sys.exit(1)
    spk = getattr(args, "speaker", None) or catalog[src][tgt][0]
    if spk not in catalog[src][tgt]:
        print(f"ERROR: speaker '{spk}' invalid for {src}->{tgt}. Options: {catalog[src][tgt]}")
        sys.exit(1)
    log_run(src, tgt, spk)
    return JobConfig(src, tgt, spk)


def _type_and_pick(page, control_locator, input_id, query, tag, what):
    q = (query or "").strip()
    try:
        page.locator(control_locator).first.click()
    except Exception:
        try:
            page.locator(input_id).click()
        except Exception:
            pass
    box = page.locator(input_id)
    try:
        box.fill("")
        box.fill(q)
    except Exception:
        pass
    page.wait_for_timeout(500)
    try:
        page.wait_for_selector('[role="option"]', timeout=DEFAULT_TIMEOUT_MS)
    except Exception:
        pass
    opts = page.locator('[role="option"]')
    try:
        count = opts.count()
    except Exception:
        count = 0
    ql = q.lower()
    best_i, best_text, best_score = -1, None, -1.0
    for i in range(count):
        try:
            t = (opts.nth(i).inner_text() or "").strip()
        except Exception:
            continue
        tl = t.lower()
        if not tl:
            continue
        if tl == ql:
            score = 1.0
        elif tl.startswith(ql):
            score = 0.95
        elif ql and ql in tl:
            score = 0.85
        else:
            score = difflib.SequenceMatcher(None, ql, tl).ratio()
        if score > best_score:
            best_i, best_text, best_score = i, t, score
    if best_i >= 0 and best_score >= 0.5:
        log(tag, what + " match -> '" + str(best_text) + "' (" + str(round(best_score, 2)) + ")")
        try:
            opts.nth(best_i).click()
            return True
        except Exception:
            pass
    log(tag, what + " -> no confident match, pressing Enter on typed text")
    try:
        box.press("Enter")
    except Exception:
        pass
    return False


def select_languages_fast(page, tag, job=None):
    log(tag, "waiting for Onboarding dialog...")
    page.get_by_role("dialog", name="Onboarding").wait_for(
        state="visible", timeout=DEFAULT_TIMEOUT_MS
    )
    log(tag, "source language (Hindi)...")
    _type_and_pick(page, ".css-8jlh21", "#react-select-4-input",
                   job.source if job else SOURCE_LANGUAGE_OPTION_TEXT, tag, "source")
    log(tag, "target language (Urdu)...")
    _type_and_pick(page, ".css-gg3tq8-control > .css-14ef2ah > .css-8jlh21", "#react-select-5-input",
                   job.target if job else TARGET_LANGUAGE_OPTION_TEXT, tag, "target")