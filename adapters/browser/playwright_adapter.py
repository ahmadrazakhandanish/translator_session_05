"""Playwright browser adapter. Implements IBrowser port."""
import time
from pathlib import Path
from typing import Any, Set
from playwright.sync_api import TimeoutError as PWTimeout
from core.ports.browser import IBrowser



PROFILES_ROOT = Path("_profiles")
DEBUG_DIR = Path("_debug")


class PlaywrightAdapter(IBrowser):
    def __init__(self, headless: bool = True):
        self.headless = headless

    def create_context(self, profile: str, block_types: Set[str]) -> Any:
        from playwright.sync_api import sync_playwright
        user_data_dir = PROFILES_ROOT / profile
        user_data_dir.mkdir(parents=True, exist_ok=True)
        pw = sync_playwright().start()
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=self.headless,
            accept_downloads=True,
            locale="en-US",
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            args=[
                "--no-first-run", "--lang=en-US",
                "--no-default-browser-check",
                "--disable-session-crashed-bubble",
                "--hide-crash-restore-bubble",
                "--blink-settings=imagesEnabled=false",
            ],
        )

        def _blocker(route):
            try:
                if route.request.resource_type in block_types:
                    return route.abort()
            except Exception:
                pass
            return route.continue_()

        ctx.route("**/*", _blocker)
        ctx._pw_instance = pw  # store for cleanup
        return ctx

    def close_context(self, ctx: Any) -> None:
        try:
            ctx.close()
        except Exception:
            pass
        try:
            ctx._pw_instance.stop()
        except Exception:
            pass

    def dump_debug(self, page: Any, profile: str, name: str, text: str) -> None:
        out = DEBUG_DIR / profile
        out.mkdir(parents=True, exist_ok=True)
        try:
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
        except Exception:
            pass
        try:
            (out / f"{name}.html").write_text(page.content(), encoding="utf-8")
        except Exception:
            pass
        (out / f"{name}.txt").write_text(text, encoding="utf-8")
