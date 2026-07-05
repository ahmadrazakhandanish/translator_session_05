"""Orchestration: actor-based pipeline with per-chunk state machines.
v4.2.0: run_all_batches replaced by ActorPool. Each chunk is a self-contained actor.
Legacy batch logic preserved for stage2-only mode and proxy hops.
"""
import shutil
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import config
from config import (
    INTERRUPT, BATCH_SIZE, DOWNLOAD_DIR, WORKING_DIRS, LEDGER_PATH,
    PROFILES_ROOT, CHUNKS_DIR, DEBUG_DIR,
    check_interrupt, Interrupted, log, needs_headful, set_output_dir, _safe_dir,
)
from profiles import (
    build_pairs, chunk_index_from_profile, next_retry_profile, output_name,
)
from features.stage1_upload.logic import run_stage1
from features.stage2_poll.logic import run_stage2
from core.actor import ChunkActor, ChunkState, ActorPool
from languages import load_catalog, JobConfig
from models import RunContext, PipelineResult


# --- Adapter-aware globals (set per run_pipeline call) ---
_active_storage = None
_active_app_ctx = None


def read_ledger():
    if _active_storage is not None:
        return _active_storage.read_ledger()
    raise RuntimeError("No storage adapter available. Pass app_ctx to run_pipeline().")


def record(profile, phase, status, **extra):
    if _active_storage is not None:
        return _active_storage.record(profile, phase, status, **extra)
    raise RuntimeError("No storage adapter available. Pass app_ctx to run_pipeline().")


def _get_browser():
    """Get browser adapter from active AppContext."""
    if _active_app_ctx is not None:
        return _active_app_ctx.get_adapter("browser")
    raise RuntimeError("No app_ctx available. Pass app_ctx to run_pipeline().")


def chunked(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


# ===========================================================================
# Actor-based pipeline (v4.2.0)
# ===========================================================================

def _actor_state_logger(actor, old_state, new_state):
    """Default callback: log every state transition to stdout."""
    msg = f"[chunk {actor.index}] {old_state.name} -> {new_state.name}"
    if actor.error:
        msg += f" ({actor.error})"
    print(msg, flush=True)


def run_actor_pipeline(pairs, ctx):
    """Main execution path: create actors from pairs and run via ActorPool."""
    browser = _get_browser()
    storage = _active_storage

    # Build actors from (profile, chunk_path) pairs
    actors = []
    for profile, chunk_fp in pairs:
        idx = chunk_index_from_profile(profile)
        if idx is None:
            idx = int(Path(chunk_fp).stem)
        actor = ChunkActor(
            index=idx,
            profile=profile,
            chunk_path=Path(chunk_fp),
            output_name=f"{idx}.mp3",
            max_retries=3,
        )
        actors.append(actor)

    print(f"\n=== Actor Pipeline: {len(actors)} chunk(s), "
          f"max_workers={ctx.batch_size} ===")

    pool = ActorPool(
        actors=actors,
        max_workers=ctx.batch_size,
        on_state_change=_actor_state_logger,
    )

    # Run all actors
    pool.run_all(
        run_stage1_fn=run_stage1,
        run_stage2_fn=run_stage2,
        storage=storage,
        browser=browser,
        job=ctx.job,
        check_interrupt_fn=check_interrupt,
    )

    # Print summary
    summary = pool.summary
    print(f"\n=== Actor Pipeline Complete ===")
    print(f"  DUBBED:   {summary[ChunkState.DUBBED]}")
    print(f"  FAILED:   {summary[ChunkState.FAILED]}")
    print(f"  PENDING:  {summary[ChunkState.PENDING]}")

    # Verify outputs on disk
    if ctx.do_verify and not INTERRUPT.is_set():
        missing = pool.verify_all(ctx.output_dir)
        if missing:
            print(f"\n  {len(missing)} chunk(s) missing on disk after actor run:")
            for actor in missing:
                print(f"    chunk {actor.index}: state={actor.state.name}, error={actor.error}")
        else:
            print(f"  All {len(actors)} chunk(s) verified on disk.")

    # Store results on ctx for compatibility
    with ctx._results_lock:
        for actor in actors:
            if actor.result:
                ctx.results.append(actor.result)

    return pool


# ===========================================================================
# Legacy functions (kept for stage2-only, proxy hops, and cleanup)
# ===========================================================================

def cleanup_workspace_full():
    """Legacy full cleanup: wipes ALL working dirs."""
    print("\n=== FULL CLEANUP (keeping only downloads/) ===")
    download_root = Path("downloads").resolve()
    for d in WORKING_DIRS:
        try:
            resolved = d.resolve()
            if resolved == download_root or download_root in resolved.parents:
                print(f"  SKIP (protected): {d}")
                continue
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                print(f"  deleted: {d}")
            else:
                print(f"  (absent): {d}")
        except Exception as e:
            print(f"  could not delete {d}: {e}")
    print(f"Kept: {DOWNLOAD_DIR}")


def cleanup_selective(pairs):
    """Selective cleanup: only delete profiles whose chunks are dubbed."""
    print("\n=== SELECTIVE CLEANUP ===")
    ledger = read_ledger()
    cleaned = 0
    kept = 0

    all_profiles = set()
    for profile, chunk_fp in pairs:
        all_profiles.add(profile)
    for (prof, phase), rec in ledger.items():
        all_profiles.add(prof)

    for profile in sorted(all_profiles):
        s2 = ledger.get((profile, "stage2"), {})
        profile_dir = PROFILES_ROOT / profile
        debug_dir = DEBUG_DIR / profile

        if s2.get("status") == "completed":
            if profile_dir.exists():
                shutil.rmtree(profile_dir, ignore_errors=True)
                cleaned += 1
            if debug_dir.exists():
                shutil.rmtree(debug_dir, ignore_errors=True)
        else:
            if profile_dir.exists():
                kept += 1

    print(f"  Cleaned: {cleaned} profile(s) (dubbed successfully)")
    print(f"  Kept:    {kept} profile(s) (chunks still missing/failed)")

    if kept == 0:
        print("  All chunks dubbed! Wiping chunks/ and _state/ too.")
        if CHUNKS_DIR.exists():
            shutil.rmtree(CHUNKS_DIR, ignore_errors=True)
            print(f"  deleted: {CHUNKS_DIR}")
        if LEDGER_PATH.parent.exists():
            shutil.rmtree(LEDGER_PATH.parent, ignore_errors=True)
            print(f"  deleted: {LEDGER_PATH.parent}")
    else:
        print(f"  Keeping chunks/ and _state/ (retry may need them).")
    print(f"  Output: {DOWNLOAD_DIR}/")


def _run_s2_batch(s2_items, ctx):
    """Run Stage 2 for a set of profiles (used by stage2-only mode)."""
    if not s2_items:
        return
    browser = _get_browser()
    with ThreadPoolExecutor(max_workers=len(s2_items)) as ex:
        futs = {ex.submit(run_stage2, p, output_name(p), _active_storage, browser): (p, fp)
                for p, fp in s2_items}
        for fut in as_completed(futs):
            res = fut.result()
            print(res, flush=True)
            with ctx._results_lock:
                ctx.results.append(res)


def run_stage2_only(pairs, ctx):
    """Stage 2 only mode (skip uploads, just poll existing projects)."""
    batches = list(chunked(pairs, ctx.batch_size))
    print(f"\n=== Stage 2 only: {len(pairs)} profile(s) in {len(batches)} batch(es) ===")
    for bnum, batch in enumerate(batches, 1):
        if INTERRUPT.is_set():
            break
        print(f"\n--- Stage 2 batch {bnum}/{len(batches)} ({len(batch)}) ---")
        ledger = ctx.ledger
        s2_items = [
            (p, fp) for p, fp in batch
            if not (ctx.resume and ledger.get((p, "stage2"), {}).get("status") == "completed")
        ]
        if s2_items:
            _run_s2_batch(s2_items, ctx)


def print_summary(pairs, ctx):
    ledger = read_ledger()
    print("\n=== SUMMARY ===")
    done = 0
    for p, _ in pairs:
        st1 = ledger.get((p, "stage1"), {}).get("status", "-")
        st2 = ledger.get((p, "stage2"), {}).get("status", "-")
        if st2 == "completed":
            done += 1
        print(f"  {p} -> {output_name(p)} | stage1={st1} stage2={st2}")
    print(f"\n{done}/{len(pairs)} fully dubbed. Output: {DOWNLOAD_DIR}/")
    if INTERRUPT.is_set():
        print("Run was interrupted - re-run with --resume to finish.")


def _first_english_speaker(catalog):
    for _s, tmap in catalog.items():
        for t, spks in tmap.items():
            if t.strip().lower() == "english" and spks:
                return spks[0]
    return None


def _run_hop2(clips, target, speaker, ctx):
    """Proxy hop 2: still uses direct ThreadPoolExecutor (not actors yet)."""
    ctx.headful = needs_headful(target)
    ctx.output_dir = set_output_dir(target)
    browser = _get_browser()
    hop2_job = JobConfig("English", target, speaker, "English", "", "")
    pending = []
    for clip in clips:
        dst = ctx.output_dir / clip.name
        if dst.exists() and dst.stat().st_size > 0:
            print("[hop2] " + clip.name + " already done, skipping")
            continue
        pending.append(clip)
    for batch in chunked(pending, ctx.batch_size):
        if INTERRUPT.is_set():
            break
        items = [(next_retry_profile(ctx), c) for c in batch]
        with ThreadPoolExecutor(max_workers=len(items)) as ex:
            futs = {ex.submit(run_stage1, p, str(c), hop2_job, _active_storage, browser): (p, c)
                    for p, c in items}
            for fut in as_completed(futs):
                print(fut.result(), flush=True)
        if INTERRUPT.is_set():
            break
        ledger = read_ledger()
        s2 = [(p, c) for p, c in items if ledger.get((p, "stage1"), {}).get("status") == "completed"]
        if s2:
            with ThreadPoolExecutor(max_workers=len(s2)) as ex:
                futs = {ex.submit(run_stage2, p, c.name, _active_storage, browser): (p, c)
                        for p, c in s2}
                for fut in as_completed(futs):
                    print(fut.result(), flush=True)


def run_proxy_pipeline(pairs, ctx):
    catalog = load_catalog()
    job = ctx.job
    eng_spk = _first_english_speaker(catalog) or job.speaker
    print("")
    print("=== PROXY HOP 1: " + str(job.source) + " -> English (speaker " + str(eng_spk) + ") ===")
    hop1 = JobConfig(job.source, "English", eng_spk, job.source, "", "")
    hop1_ctx = RunContext(
        job=hop1, batch_size=ctx.batch_size, resume=ctx.resume,
        do_verify=True, do_cleanup=False,
    )
    run_pipeline(pairs, hop1_ctx, app_ctx=_active_app_ctx)
    eng_dir = DOWNLOAD_DIR / _safe_dir("English")
    eng_clips = sorted([p for p in eng_dir.glob("*.mp3") if p.stem.isdigit()],
                       key=lambda p: int(p.stem))
    if not eng_clips:
        print("PROXY: hop 1 produced no English clips; aborting before hop 2.")
        return
    print("")
    print("=== PROXY HOP 2: English -> " + str(job.target) + " (" + str(len(eng_clips)) + " clip(s)) ===")
    _run_hop2(eng_clips, job.target, job.speaker, ctx)
    if ctx.do_cleanup and not INTERRUPT.is_set():
        cleanup_selective(pairs)


# ===========================================================================
# Main entry point
# ===========================================================================

def run_pipeline(pairs, ctx, app_ctx=None):
    """Main entry point. Uses ActorPool for standard runs."""
    global _active_storage, _active_app_ctx
    _active_app_ctx = app_ctx
    _active_storage = app_ctx.get_adapter("storage") if app_ctx else None
    job = ctx.job

    # Proxy pipeline redirect
    if job is not None and getattr(job, "desired_source", "") and job.desired_source != job.source:
        return run_proxy_pipeline(pairs, ctx)

    # Setup output dir and headful mode
    if job is not None:
        ctx.output_dir = set_output_dir(getattr(job, "target", "") or "output")
    ctx.headful = needs_headful(job.target if job else None)
    if ctx.headful:
        print("[mode] CJK target -> running headful (visible browser).")
    ctx.retry_counter = 0
    ctx.ledger = read_ledger() if ctx.resume else {}

    # Execute
    if ctx.stage2_only:
        print("\nStage 2 only mode - skipping Stage 1.")
        run_stage2_only(pairs, ctx)
    else:
        pool = run_actor_pipeline(pairs, ctx)

    # Cleanup
    if ctx.do_cleanup and not INTERRUPT.is_set():
        cleanup_selective(pairs)

    print_summary(pairs, ctx)
    print(f"State ledger: {LEDGER_PATH}")
