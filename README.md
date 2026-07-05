# Translator Session 05 — YouTube Audio/Video Translation Automation

> A modular Python automation system that translates and dubs audio/video between languages using web automation, transcription, media processing, and plugin-based orchestration.

This project is designed for practical, production-style automation work and demonstrates:
- Browser automation with **Playwright + Chromium**
- Media processing with **ffmpeg/ffprobe**
- Service orchestration for **ScreenApp** (transcription) and **Maestra** (AI dubbing)
- A **plugin-style architecture** with core ports/adapters and feature modules
- Multi-step, retry-aware pipelines for both single-speaker and multi-speaker dubbing

---

## Why this project matters

For tech enthusiasts and hiring teams, this repository showcases end-to-end engineering skills across:
- Systems thinking and workflow orchestration
- Automation reliability under flaky web UIs
- Interface-driven architecture (ports/adapters)
- Data and artifact lifecycle design
- Real-world debugging and failure handling in automation-heavy stacks

---

## What the app does

The app automates translation/dubbing workflows from input media to dubbed output:

### 1) Single-speaker flow
1. Accept media input and job configuration (source language, target language, voice)
2. Split media into manageable chunks
3. Use Maestra automation to upload chunk, select language/voice, and generate voiceover
4. Poll Maestra for completed dubbed output
5. Download dubbed audio and store run records

### 2) Multi-speaker flow
1. Select media
2. Split media into parts (for size/duration constraints)
3. Transcribe using ScreenApp automation
4. Sanitize transcript output
5. Split transcript into time-bound chunks
6. Cut media into speaker/time clips
7. Detect speakers from clip naming conventions
8. Assign voices per speaker (GUI-assisted)
9. Run per-clip Stage 1 + Stage 2 dubbing loops with retries
10. Merge/export dubbed clips (if configured)

---

## High-level architecture

The repository follows a layered modular structure:

- **Root orchestration and entrypoints**
  - `main.py` (entrypoint)
  - `gui.py` (UI-driven workflow execution)
  - `bootstrap.py` (composition root / dependency wiring)
  - `pipeline.py` (pipeline orchestration)
  - `config.py`, `models.py`, `profiles.py`, `languages.py`, `presets.py`

- **Core framework (`core/`)**
  - `actor.py` — actor lifecycle/state handling
  - `app_context.py` — runtime context and dependency references
  - `events.py`, `event_bus.py` — event contracts/pub-sub
  - `plugin_base.py` — plugin contract
  - `ports/` — abstract interfaces for browser/media/storage/merge

- **Adapters (`adapters/`)**
  - `browser/playwright_adapter.py` — Playwright integration
  - `media/ffmpeg_adapter.py` — ffmpeg media operations
  - `media/merge_adapter.py` — merge/export operations
  - `storage/jsonl_storage.py` — run/ledger persistence

- **Feature plugins (`features/`)**
  - `stage1_upload` — Maestra Stage 1 (upload/voice setup)
  - `stage2_poll` — Maestra Stage 2 (poll/capture/download)
  - `transcriber` — ScreenApp transcription automation
  - `part_splitter` — part extraction
  - `sanitizer` — transcript cleanup
  - `transcript_splitter` — transcript chunking
  - `media_splitter` — clip generation
  - `multi_speaker` — multi-speaker orchestration and mapping
  - `merge_export` — merge/export of outputs
  - `pretranslation` — pre-processing/translation stage hooks
  - `notification` — completion/failure notifications

---

## External systems integrated

- **ScreenApp**: transcription workflow automation
- **Maestra**: dubbing generation and output retrieval
- **Playwright/Chromium**: browser control and interaction
- **ffmpeg/ffprobe**: splitting, probing, and merging media

---

## Data and runtime artifacts

Common artifacts produced/consumed during runs:

- Input media (`.mp4`, `.mp3`)
- Part files (`<= target duration`) from part splitter
- Transcript text files (`*_transcript.txt`)
- Sanitized transcript outputs (`.clean.json`, `.clean.txt`)
- Chunk metadata (`transcript.chunks.json`)
- Generated clips (`clips/*.mp3`)
- Dubbed outputs (`dubbed/*.mp3`, downloads folders)
- Merge/export outputs
- State/ledger records (`_state/...`)
- Profile/session artifacts (`_profiles/...`)
- Voice/language/supporting JSON catalogs:
  - `languages_scraped.json`
  - `speakers_scraped.json`
  - `used_emails.json`
  - `presets.json`

---

## Repository structure (summary)

```text
.
├── main.py
├── gui.py
├── bootstrap.py
├── pipeline.py
├── config.py
├── models.py
├── profiles.py
├── languages.py
├── presets.py
├── adapters/
│   ├── browser/playwright_adapter.py
│   ├── media/ffmpeg_adapter.py
│   ├── media/merge_adapter.py
│   └── storage/jsonl_storage.py
├── core/
│   ├── actor.py
│   ├── app_context.py
│   ├── events.py
│   ├── event_bus.py
│   ├── plugin_base.py
│   └── ports/
└── features/
    ├── stage1_upload/
    ├── stage2_poll/
    ├── transcriber/
    ├── part_splitter/
    ├── sanitizer/
    ├── transcript_splitter/
    ├── media_splitter/
    ├── multi_speaker/
    ├── merge_export/
    ├── pretranslation/
    └── notification/
```

---

## Setup (typical)

> Adjust commands to your environment/shell.

1. Install Python 3.10+
2. Install project dependencies
3. Install Playwright browser binaries
4. Ensure `ffmpeg` and `ffprobe` are available in PATH
5. Run via GUI or entrypoint scripts

Example:

```bash
pip install -r requirements.txt
playwright install chromium
# ensure ffmpeg/ffprobe installed and available
python main.py
```

---

## Reliability practices in this project

- Retry-aware stage execution (including browser/profile reattempt patterns)
- Plugin boundaries to isolate feature concerns
- Event-driven signaling for state/progress communication
- Structured JSON/JSONL data for checkpoints, presets, and run history
- Separation of contracts (`core/ports`) and implementations (`adapters`)

---

## Known operational caveats

Because this system automates third-party web UIs, failures can be caused by UI/layout changes and timing variance. Common categories:
- Delayed modals and asynchronous rendering
- Selector drift in external platforms
- Profile/session reuse issues
- Language/voice mapping mismatches
- Inconsistent transcript speaker labeling affecting multi-speaker grouping

If debugging, verify:
- active selectors and page states
- timeout values and retry paths
- artifact generation at each stage
- mapping consistency for language/voice catalogs

---

## For hiring teams / evaluators

This repository demonstrates:
- End-to-end ownership of an automation-heavy product workflow
- Practical architecture beyond scripts (modular core + adapters + plugins)
- Engineering tradeoffs in reliability, retries, and operational diagnostics
- Product-oriented implementation that bridges UX, automation, and media tooling

If you are evaluating this work, focus on:
- `pipeline.py` and `core/actor.py` for orchestration strategy
- `features/*/logic.py` for workflow decomposition
- `adapters/*` for integration quality and abstraction fidelity
- `gui.py` for user-driven pipeline control

---

## Roadmap ideas

- Consolidate duplicate utility/logic modules where applicable
- Strengthen selector abstraction and UI drift resilience
- Add richer run diagnostics dashboard from JSONL/state artifacts
- Expand test coverage around parsing, mapping, and retry logic
- Improve workspace isolation for runtime artifacts

---

## License

Add your preferred license here (MIT/Apache-2.0/etc.).

---

## Author

Built and maintained by **@ahmadrazakhandanish**.
