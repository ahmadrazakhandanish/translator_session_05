"""Stage 1 business logic. Extracted from stage1.py.
Receives adapters via DI, never imports them directly."""
import traceback
from pathlib import Path
from dataclasses import dataclass

# Import only config constants (no adapters)
from config import (
    URL, BLOCK_RESOURCE_TYPES, DEFAULT_TIMEOUT_MS, NAV_TIMEOUT_MS,
    UPLOAD_TIMEOUT_MS, VOICE_TIMEOUT_MS, CONFIRM_TIMEOUT_MS,
    VOICE_ACTOR_NAME, check_interrupt, Interrupted, log,
)
from languages import select_languages_fast, build_deep_url


@dataclass
class Step1State:
    attached: bool = False
    uploaded: bool = False
    voice: bool = False
    confirmed: bool = False


def _with_retry(tag, label, fn, retries=2):
    import time
    delay = 0.4
    for attempt in range(1, retries + 1):
        check_interrupt()
        try:
            return fn()
        except Interrupted:
            raise
        except Exception as e:
            if attempt == retries:
                raise
            log(tag, f"step '{label}' retry {attempt}/{retries}: {e}")
            time.sleep(delay)
            delay = min(delay * 1.8, 5)


def _select_voice(page, name, timeout=VOICE_TIMEOUT_MS):
    try:
        box = page.get_by_placeholder("Search for a speaker...")
        box.wait_for(state="visible", timeout=8000)
        box.click()
        box.fill("")
        box.fill(name)
        page.wait_for_timeout(600)
    except Exception:
        pass
    loc = page.get_by_text(name, exact=True).first
    try:
        loc.scroll_into_view_if_needed(timeout=6000)
    except Exception:
        pass
    try:
        loc.wait_for(state="visible", timeout=6000)
        loc.click(timeout=timeout)
    except Exception:
        loc.click(force=True, timeout=timeout)


def run_stage1(profile, file_path, job, storage, browser):
    """Execute Stage 1. Returns result string."""
    tag = profile
    fp = Path(file_path)
    if not fp.exists():
        storage.record(profile, "stage1", "failed", error="chunk not found", file=str(fp))
        return f"[{tag}] STAGE1 ERROR: chunk missing {fp}"

    st = Step1State()
    try:
        check_interrupt()
        ctx = browser.create_context(profile, BLOCK_RESOURCE_TYPES)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(DEFAULT_TIMEOUT_MS)
            page.set_default_navigation_timeout(NAV_TIMEOUT_MS)

            deep_url = build_deep_url(job.source, job.target) if job else None
            nav_url = deep_url or URL

            _with_retry(tag, "navigate",
                        lambda: page.goto(nav_url, wait_until="domcontentloaded"))

            if not deep_url:
                _with_retry(tag, "languages", lambda: select_languages_fast(page, tag, job))

            def attach():
                fi = page.locator("input[type='file']").first
                fi.wait_for(state="attached", timeout=UPLOAD_TIMEOUT_MS)
                fi.set_input_files(str(fp))
            _with_retry(tag, "attach", attach)
            st.attached = True

            def upload():
                # set_input_files already fires native input/change events,
                # which is what the site's JS listens on to start uploading.
                # Click the button only if it's already visible; otherwise
                # just wait for the actual completion signal (speaker search
                # box appearing means the upload finished and the next
                # screen rendered).
                try:
                    btn = page.get_by_role("button", name="Upload File")
                    btn.wait_for(state="visible", timeout=3000)
                    btn.click(timeout=3000)
                except Exception:
                    pass
                page.get_by_placeholder("Search for a speaker...").wait_for(
                    state="attached", timeout=UPLOAD_TIMEOUT_MS
                )
            _with_retry(tag, "upload", upload)
            st.uploaded = True

            _with_retry(tag, "voice",
                lambda: _select_voice(page, job.speaker if job else VOICE_ACTOR_NAME))
            st.voice = True

            _with_retry(tag, "confirm",
                lambda: page.get_by_role("button", name="Voiceover").click(timeout=CONFIRM_TIMEOUT_MS))
            st.confirmed = True

            status = ("completed" if st.confirmed else
                      "voice_selected" if st.voice else
                      "uploaded" if st.uploaded else
                      "attached" if st.attached else "started")
            storage.record(profile, "stage1", status, file=str(fp))
            log(tag, f"STAGE1 done - {status}")
            return f"[{tag}] STAGE1 {status.upper()}"
        except Exception as e:
            if not isinstance(e, Interrupted):
                storage.record(profile, "stage1", "failed", error=str(e), file=str(fp))
            raise
        finally:
            browser.close_context(ctx)
    except Interrupted:
        storage.record(profile, "stage1", "interrupted")
        return f"[{tag}] STAGE1 INTERRUPTED"
    except Exception as e:
        return f"[{tag}] STAGE1 FAILED: {e}"
