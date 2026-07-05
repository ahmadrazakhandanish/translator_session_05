"""Stage 2 business logic. Extracted from stage2.py."""
import time
import requests
from pathlib import Path
import config
from config import (
    URL, BLOCK_RESOURCE_TYPES_S2, DEFAULT_TIMEOUT_MS, NAV_TIMEOUT_MS,
    AUDIO_URL_PATTERN, DUB_FIRST_WAIT_S, CAPTURE_TIMEOUT_S, POLL_MS,
    check_interrupt, Interrupted, log,
)
from profiles import output_name


def run_stage2(profile, out_filename, storage, browser):
    tag = profile
    if out_filename is None:
        out_filename = output_name(profile)
    captured = {"url": None}
    try:
        check_interrupt()
        ctx = browser.create_context(profile, BLOCK_RESOURCE_TYPES_S2)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(DEFAULT_TIMEOUT_MS)
            page.set_default_navigation_timeout(NAV_TIMEOUT_MS)

            def on_response(r):
                if captured["url"]:
                    return
                try:
                    if r.status == 200 and AUDIO_URL_PATTERN.search(r.url):
                        captured["url"] = r.url
                except Exception:
                    pass
            ctx.on("response", on_response)

            page.goto(URL, wait_until="domcontentloaded")

            try:
                page.get_by_text("AI Dubbing").first.click(timeout=DEFAULT_TIMEOUT_MS)
            except Exception:
                pass

            time.sleep(DUB_FIRST_WAIT_S)

            deadline = time.time() + CAPTURE_TIMEOUT_S
            while captured["url"] is None and time.time() < deadline:
                check_interrupt()
                page.wait_for_timeout(POLL_MS)

            if captured["url"]:
                config.ACTIVE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                out = config.ACTIVE_OUTPUT_DIR / out_filename
                resp = requests.get(captured["url"], timeout=180)
                resp.raise_for_status()
                out.write_bytes(resp.content)
                log(profile, f"saved {out} ({len(resp.content):,} bytes)")
                storage.record(profile, "stage2", "completed",
                               audio_url=captured["url"], out=str(out))
                return f"[{tag}] STAGE2 COMPLETED -> {out_filename}"

            storage.record(profile, "stage2", "no_audio")
            return f"[{tag}] STAGE2 NO_AUDIO"
        finally:
            browser.close_context(ctx)
    except Interrupted:
        storage.record(profile, "stage2", "interrupted")
        return f"[{tag}] STAGE2 INTERRUPTED"
    except Exception as e:
        storage.record(profile, "stage2", "error", error=str(e))
        return f"[{tag}] STAGE2 ERROR: {e}"
