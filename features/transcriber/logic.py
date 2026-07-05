"""Transcriber logic: upload audio to screenapp.io and extract transcript.

Flow (as of July 2026):
  1. Upload on /transcription page
  2. Signup modal appears (over library background) AFTER A DELAY
  3. Fill: #signup-email-input, #signup-profile-name, #signup-password-input
  4. Click #signup-button ("Start Free")
  5. Dismiss free trial modal
  6. My Recordings -> wait Importing/Just now -> tile -> Transcript -> extract

KEY FIX (v6): "Continue with Google" is the DEFINITIVE signal that the signup
form is present. We wait for that text (long timeout) before deciding anything.
Only if it never appears do we assume already-logged-in. The form appears after
a delay, so we must NOT bail early to "assuming logged in".
"""
import sys
import time
import os
import json
import subprocess
import random
import string
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout


# --- Config ---
EMAIL_DOMAIN = "rulersonline.com"
USED_EMAIL_FILE = "used_emails.json"
DEFAULT_TIMEOUT = 90000
NAV_TIMEOUT = 120000
UPLOAD_TIMEOUT = 300000
TURNSTILE_POLL_SECONDS = 60
SIGNUP_OUTCOME_TIMEOUT = 25000
RELOAD_WAIT_AFTER = 7000
# How long to wait for the signup form ("Continue with Google") to appear
# after upload. The form can be slow, so give it plenty of time.
SIGNUP_APPEAR_TIMEOUT = 45000
GOOGLE_TEXT = "Continue with Google"
NL = chr(10)

EMAIL_SELECTORS = [
    "#signup-email-input",
    "input[type='email']",
    "input[placeholder*='mail' i]",
]


# --- Email generation ---

def _load_json(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def _save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _generate_email(used_set):
    while True:
        prefix_letter = random.choice(string.ascii_lowercase)
        digits = "".join(random.choices(string.digits, k=random.randint(2, 3)))
        tail = "".join(random.choices(string.ascii_lowercase, k=random.randint(4, 6)))
        prefix = prefix_letter + digits + tail
        email = f"{prefix}@{EMAIL_DOMAIN}"
        if email not in used_set:
            return email


def _mark_used(email):
    used = _load_json(USED_EMAIL_FILE)
    if email not in used:
        used.append(email)
        _save_json(USED_EMAIL_FILE, used)


# --- Browser helpers ---

def _make_fresh_browser(pw):
    profile_dir = tempfile.mkdtemp(prefix="screenapp_")
    browser = pw.chromium.launch_persistent_context(
        user_data_dir=profile_dir,
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
        ignore_https_errors=True,
    )
    page = browser.new_page()
    page.set_default_timeout(DEFAULT_TIMEOUT)
    page.add_init_script(
        """Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"""
    )
    return browser, page, profile_dir


def _nuke_browser(browser, profile_dir):
    try:
        browser.close()
    except Exception:
        pass
    try:
        shutil.rmtree(profile_dir, ignore_errors=True)
    except Exception:
        pass


def _goto_with_retry(page, url, retries=4, settle_ms=3000):
    for attempt in range(1, retries + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
            page.wait_for_timeout(settle_ms)
            return True
        except Exception as e:
            print(f"  [nav] attempt {attempt}/{retries}: {e}")
            if attempt < retries:
                time.sleep(4)
    return False


# --- Upload ---

def _upload_file(page, audio_file, max_retries=3):
    for attempt in range(1, max_retries + 1):
        print(f"  [upload] Attempt {attempt}/{max_retries}...", flush=True)
        page.wait_for_timeout(2000)

        try:
            file_inputs = page.locator("input[type='file']")
            count = file_inputs.count()
            if count > 0:
                print(f"  [upload] Found {count} file input(s), setting file directly...")
                page.evaluate("""
                    () => {
                        const inputs = document.querySelectorAll('input[type="file"]');
                        inputs.forEach(inp => {
                            inp.style.display = 'block';
                            inp.style.opacity = '1';
                            inp.style.position = 'relative';
                        });
                    }
                """)
                page.wait_for_timeout(500)
                file_inputs.first.set_input_files(audio_file)
                page.wait_for_timeout(3000)

                try:
                    uploading = page.get_by_text("Uploading", exact=False)
                    uploading.wait_for(state="visible", timeout=8000)
                    print("  [upload] Upload started...")
                    uploading.wait_for(state="hidden", timeout=UPLOAD_TIMEOUT)
                    print("  [upload] Upload complete.")
                    return True
                except Exception:
                    page.wait_for_timeout(5000)
                    if not page.get_by_text("Drag and drop", exact=False).is_visible(timeout=2000):
                        print("  [upload] Upload accepted (page transitioned).")
                        return True
        except Exception as e:
            print(f"  [upload] File input strategy failed: {e}")

        try:
            btn = page.locator("button:has-text('Upload File')").first
            if btn.is_visible(timeout=3000):
                print("  [upload] Clicking 'Upload File' button...")
                with page.expect_file_chooser(timeout=15000) as fc_info:
                    btn.click(force=True)
                fc_info.value.set_files(audio_file)
                page.wait_for_timeout(3000)
                try:
                    uploading = page.get_by_text("Uploading", exact=False)
                    uploading.wait_for(state="visible", timeout=8000)
                    uploading.wait_for(state="hidden", timeout=UPLOAD_TIMEOUT)
                    print("  [upload] Upload complete.")
                    return True
                except Exception:
                    page.wait_for_timeout(5000)
                    if not page.get_by_text("Drag and drop", exact=False).is_visible(timeout=2000):
                        print("  [upload] Upload accepted.")
                        return True
        except Exception as e:
            print(f"  [upload] Button click strategy failed: {e}")

        if attempt < max_retries:
            print("  [upload] Retrying... reloading page.")
            page.reload(wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
            page.wait_for_timeout(5000)

    raise RuntimeError("Could not upload file after all attempts.")


# --- Signup detection ---

def _wait_for_signup_form(page, timeout=SIGNUP_APPEAR_TIMEOUT):
    """Wait for the signup form to appear.

    "Continue with Google" is the DEFINITIVE signal that the signup form is
    present. The form can appear after a delay, so we poll for the full timeout
    before giving up. Returns True if the form appeared.
    """
    print(f"  [auth] Waiting up to {timeout // 1000}s for signup form "
          f"('{GOOGLE_TEXT}')...", flush=True)
    deadline = time.time() + (timeout / 1000.0)
    while time.time() < deadline:
        # Primary signal: "Continue with Google"
        try:
            if page.get_by_text(GOOGLE_TEXT, exact=False).is_visible(timeout=500):
                print("  [auth] Signup form detected ('Continue with Google' present).", flush=True)
                return True
        except Exception:
            pass
        # Secondary signal: email input is visible
        for sel in EMAIL_SELECTORS:
            try:
                if page.locator(sel).first.is_visible(timeout=300):
                    print(f"  [auth] Signup form detected (email input '{sel}').", flush=True)
                    return True
            except Exception:
                continue
        # If we've clearly landed on the library (recording tiles), stop waiting
        try:
            if page.locator("[data-testid='video-grid-tile']").count() > 0:
                # But only trust this if the Google button is NOT present
                if not page.get_by_text(GOOGLE_TEXT, exact=False).is_visible(timeout=300):
                    print("  [auth] Library tiles visible, no signup form. Logged in.", flush=True)
                    return False
        except Exception:
            pass
        page.wait_for_timeout(500)
    print("  [auth] Signup form did not appear within timeout.", flush=True)
    return False


def _find_email_input(page, timeout=8000):
    """Locate the signup email input. Returns locator or None."""
    deadline = time.time() + (timeout / 1000.0)
    while time.time() < deadline:
        for sel in EMAIL_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.is_visible(timeout=400):
                    return loc
            except Exception:
                continue
        try:
            loc = page.get_by_role("textbox", name="Email Address")
            if loc.is_visible(timeout=400):
                return loc
        except Exception:
            pass
        page.wait_for_timeout(300)
    return None


# --- Free trial modal / payment popup ---

def _dismiss_trial_modal(page, timeout=8000):
    try:
        modal = page.locator("[data-testid='free-trial-modal']")
        modal.wait_for(state="visible", timeout=timeout)
        print("  [modal] Free trial modal detected. Closing...")
        page.wait_for_timeout(500)
    except Exception:
        return False

    for sel in ["[data-testid='free-trial-modal'] > button",
                "[data-testid='free-trial-modal'] button:has(svg)"]:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=2000):
                btn.click()
                page.wait_for_timeout(1000)
                print("  [modal] Closed free trial modal.")
                return True
        except Exception:
            continue

    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)
        return True
    except Exception:
        return False


def _dismiss_payment_popup(page, timeout=5000):
    if _dismiss_trial_modal(page, timeout=timeout):
        return True
    try:
        popup = page.get_by_text("Try ScreenApp free for 7 days", exact=False)
        popup.wait_for(state="visible", timeout=timeout)
    except Exception:
        return False
    print("  [popup] Payment wall - closing...")
    for sel in ["[data-testid='free-trial-modal'] > button",
                "button:has(svg.lucide-x)", "button[aria-label='Close']",
                "[role='dialog'] button:has(svg)"]:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1500):
                btn.click(timeout=3000)
                page.wait_for_timeout(800)
                return True
        except Exception:
            continue
    page.keyboard.press("Escape")
    page.wait_for_timeout(800)
    return True


# --- Signup form filling ---

def _fill_and_submit(page, email_input, email, name, password):
    """Fill the signup form and submit. Returns True/False."""
    try:
        email_input.click()
        email_input.fill("")
        email_input.fill(email)
        print(f"  [signup] Email: {email}", flush=True)
    except Exception as e:
        print(f"  [signup] Failed to fill email: {e}")
        return False

    page.wait_for_timeout(400)

    # Name
    filled_name = False
    for sel in ["#signup-profile-name"]:
        try:
            loc = page.locator(sel)
            if loc.is_visible(timeout=1500):
                loc.click()
                loc.fill(name)
                print(f"  [signup] Name: {name}", flush=True)
                filled_name = True
                break
        except Exception:
            continue
    if not filled_name:
        try:
            loc = page.get_by_role("textbox", name="Name")
            if loc.is_visible(timeout=1500):
                loc.click()
                loc.fill(name)
                print(f"  [signup] Name (aria): {name}", flush=True)
        except Exception:
            print("  [signup] Name field not present.")

    page.wait_for_timeout(400)

    # Password
    filled_pw = False
    for sel in ["#signup-password-input"]:
        try:
            loc = page.locator(sel)
            if loc.is_visible(timeout=1500):
                loc.click()
                loc.fill(password)
                print("  [signup] Password filled.", flush=True)
                filled_pw = True
                break
        except Exception:
            continue
    if not filled_pw:
        try:
            loc = page.get_by_role("textbox", name="Password")
            if loc.is_visible(timeout=1500):
                loc.click()
                loc.fill(password)
                print("  [signup] Password (aria) filled.", flush=True)
        except Exception:
            print("  [signup] Password field not present.")

    page.wait_for_timeout(400)

    # Captcha (manual solve if present)
    try:
        frame = page.locator("iframe[src*='challenges.cloudflare.com']")
        if frame.is_visible(timeout=3000):
            print("  [turnstile] CAPTCHA visible - solve it in the browser window...", flush=True)
            for i in range(TURNSTILE_POLL_SECONDS):
                try:
                    token = page.evaluate("""
                    () => {
                        for (const s of ['input[name="cf-turnstile-response"]',
                                         'textarea[name="cf-turnstile-response"]']) {
                            const el = document.querySelector(s);
                            if (el && el.value && el.value.length > 10) return el.value;
                        }
                        return null;
                    }
                    """)
                    if token:
                        print(f"  [turnstile] Token acquired ({i+1}s).")
                        break
                except Exception:
                    pass
                page.wait_for_timeout(1000)
    except Exception:
        pass

    # Submit
    page.wait_for_timeout(400)
    for sel in ["#signup-button"]:
        try:
            btn = page.locator(sel)
            if btn.is_visible(timeout=2000):
                btn.click(timeout=10000)
                print("  [signup] Clicked #signup-button.", flush=True)
                return True
        except Exception:
            continue
    for label in ["Start Free", "Sign up", "Create Account", "Continue"]:
        try:
            btn = page.get_by_role("button", name=label)
            if btn.is_visible(timeout=1500):
                btn.click(timeout=8000)
                print(f"  [signup] Clicked '{label}'.", flush=True)
                return True
        except Exception:
            continue
    print("  [signup] Could not find submit button!")
    return False


def _do_signup(page, output_path):
    """Run the full signup loop. Returns the transcript path via extraction."""
    print("  [auth] Filling signup form with temp mail...", flush=True)
    for _try in range(4):
        used_set = set(_load_json(USED_EMAIL_FILE))
        email = _generate_email(used_set)
        name = "".join(random.choices(string.ascii_lowercase, k=6)) + str(random.randint(10, 99))
        password = "Px" + "".join(random.choices(string.ascii_letters + string.digits, k=10)) + "!"

        email_input = _find_email_input(page, timeout=8000)
        if email_input is None:
            # Form gone -> signup likely succeeded
            print("  [auth] Email input gone, signup likely done.", flush=True)
            break

        if not _fill_and_submit(page, email_input, email, name, password):
            _mark_used(email)
            page.wait_for_timeout(1500)
            continue

        _mark_used(email)
        page.wait_for_timeout(3000)

        # Success signals
        if _dismiss_trial_modal(page, timeout=6000):
            print("  [auth] Signup succeeded (trial modal dismissed).", flush=True)
            break
        # Form gone AND Google button gone = we're through
        google_gone = True
        try:
            google_gone = not page.get_by_text(GOOGLE_TEXT, exact=False).is_visible(timeout=1500)
        except Exception:
            google_gone = True
        if _find_email_input(page, timeout=2000) is None and google_gone:
            print("  [auth] Signup succeeded (form gone).", flush=True)
            break
        print("  [auth] Signup not complete, retrying with new email...", flush=True)
        page.wait_for_timeout(1000)

    _dismiss_payment_popup(page, timeout=4000)
    return _extract_transcript(page, output_path)


# --- Transcript extraction ---

def _navigate_to_recordings(page):
    try:
        my_rec = page.get_by_text("My Recordings", exact=False)
        if my_rec.is_visible(timeout=5000):
            my_rec.click()
            page.wait_for_timeout(2000)
            print("  [nav] Clicked 'My Recordings'.")
            return True
    except Exception:
        pass
    try:
        page.goto("https://screenapp.io/app/#/library", wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
        page.wait_for_timeout(3000)
        return True
    except Exception:
        return False


def _extract_transcript(page, output_path):
    try:
        _dismiss_payment_popup(page, timeout=6000)
        _navigate_to_recordings(page)
        _dismiss_payment_popup(page, timeout=3000)

        print("  [extract] Waiting for processing...")
        importing = page.get_by_text("Importing", exact=False)
        just_now = page.get_by_text("Just now", exact=False)
        elapsed = 0
        try:
            importing.wait_for(state="visible", timeout=30000)
        except Exception:
            pass
        while elapsed < 300000:
            try:
                if just_now.is_visible(timeout=300):
                    break
            except Exception:
                pass
            try:
                if not importing.is_visible(timeout=300):
                    break
            except Exception:
                break
            page.wait_for_timeout(500)
            elapsed += 500
        page.wait_for_timeout(1500)

        for attempt in range(5):
            try:
                _dismiss_trial_modal(page, timeout=1500)
                _dismiss_payment_popup(page, timeout=1500)
                tile = page.locator("[data-testid='video-grid-tile']").first
                tile.wait_for(state="visible", timeout=8000)
                tile.click(timeout=10000)
                break
            except Exception:
                page.reload(wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
                page.wait_for_timeout(RELOAD_WAIT_AFTER)
                _dismiss_trial_modal(page, timeout=3000)
                _dismiss_payment_popup(page, timeout=4000)
        page.wait_for_timeout(3000)

        try:
            page.get_by_text("Transcript", exact=True).click(timeout=15000)
            page.wait_for_timeout(3000)
        except Exception:
            page.wait_for_timeout(10000)
            try:
                page.get_by_text("Transcript", exact=True).click(timeout=15000)
                page.wait_for_timeout(3000)
            except Exception:
                print("  [transcript] Could not find Transcript tab.")

        container = page.locator(".h-full.overflow-auto")
        container.wait_for(state="visible", timeout=DEFAULT_TIMEOUT)
        text = container.inner_text()
        Path(output_path).write_text(text, encoding="utf-8")
        print(f"  Transcript saved -> {output_path}")
        page.wait_for_timeout(2000)
        return output_path
    except Exception as e:
        raise RuntimeError(f"Transcript extraction failed: {e}")


# --- Main session ---

def _run_session(pw, audio_file, output_path):
    browser, page, profile_dir = _make_fresh_browser(pw)
    try:
        if not _goto_with_retry(page, "https://screenapp.io/transcription"):
            raise RuntimeError("screenapp.io unreachable")

        _upload_file(page, audio_file)
        page.wait_for_timeout(2000)

        # DEFINITIVE CHECK: wait (long) for the signup form to appear.
        # "Continue with Google" is the only reliable "you are on the form" signal.
        # The form appears after a delay, so DO NOT assume logged-in early.
        if _wait_for_signup_form(page, timeout=SIGNUP_APPEAR_TIMEOUT):
            return _do_signup(page, output_path)

        # Form never appeared -> genuinely logged in already
        print("  [auth] No signup form appeared. Assuming logged in.", flush=True)
        _dismiss_payment_popup(page, timeout=5000)
        return _extract_transcript(page, output_path)

    finally:
        _nuke_browser(browser, profile_dir)


# --- Entry point ---

def run_transcribe(audio_path: str, output_dir: Optional[str] = None) -> dict:
    """Transcribe an audio file via screenapp.io."""
    audio = Path(audio_path)
    if not audio.exists():
        raise FileNotFoundError(f"Audio not found: {audio}")

    if output_dir:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = audio.parent

    output_path = str(out_dir / f"{audio.stem}_transcript.txt")

    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "chrome.exe", "/T"],
                       capture_output=True)
        time.sleep(2)

    with sync_playwright() as pw:
        while True:
            try:
                result_path = _run_session(pw, str(audio), output_path)
                return {"transcript_path": result_path, "audio_path": str(audio)}
            except RuntimeError as e:
                if "unreachable" in str(e):
                    print(f"  Session error: {e}. Retrying in 5s...")
                    time.sleep(5)
                else:
                    raise
