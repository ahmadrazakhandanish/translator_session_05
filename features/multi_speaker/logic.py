"""Multi-speaker dubbing logic: dub each clip with its assigned voice.

Input:  clips directory + voice_assignment {speaker: voice_actor}
Output: dubbed mp3s in output_dir, one per clip

Uses the SAME run_stage1 / run_stage2 functions as the single-speaker flow,
AND the SAME per-clip retry mechanism (mirrors core.actor.ChunkActor.run):
each clip retries Stage 1 + Stage 2 up to MAX_RETRIES times before giving up.
This is what makes the single-speaker pipeline resilient to transient Maestra
UI failures (voice not visible, Upload File timeout, etc), and multi-speaker
now behaves identically.
"""
from pathlib import Path
from dataclasses import replace
from typing import Dict, Optional, List
from concurrent.futures import ThreadPoolExecutor, as_completed

from features.multi_speaker.detection import detect_speakers, list_clips
from features.stage1_upload.logic import run_stage1
from features.stage2_poll.logic import run_stage2
from profiles import next_retry_profile
from models import RunContext
from config import check_interrupt, Interrupted, log

# Same retry budget the old single-speaker ActorPool used.
MAX_RETRIES = 3


def _dub_single_clip(profile: str, clip_path: Path, out_name: str,
                     job, voice: str, storage, browser) -> dict:
    """Dub a single clip with a specific voice, WITH RETRIES.

    Mirrors core.actor.ChunkActor.run: retries Stage 1 + Stage 2 up to
    MAX_RETRIES times. A fresh retry profile is minted on each attempt so a
    poisoned browser session doesn't doom the clip.
    """
    # Override the job's speaker with this clip's assigned voice
    clip_job = replace(job, speaker=voice)
    tag = profile
    ctx = RunContext(job=job)

    retry_count = 0
    last_result = ""

    while retry_count <= MAX_RETRIES:
        try:
            check_interrupt()

            # Stage 1: upload + select voice
            s1_result = run_stage1(profile, str(clip_path), clip_job, storage, browser)
            last_result = s1_result
            log(tag, s1_result)

            if "COMPLETED" not in s1_result.upper():
                retry_count += 1
                if retry_count > MAX_RETRIES:
                    return {"clip": str(clip_path), "profile": profile, "voice": voice,
                            "status": "s1_failed", "result": s1_result,
                            "retries": retry_count - 1}
                # Fresh profile for the retry
                profile = next_retry_profile(ctx)
                tag = profile
                log(tag, f"[multi_speaker] Stage 1 retry {retry_count}/{MAX_RETRIES} "
                         f"for {clip_path.name}")
                continue

            check_interrupt()

            # Stage 2: poll + download
            s2_result = run_stage2(profile, out_name, storage, browser)
            last_result = s2_result
            log(tag, s2_result)

            if "COMPLETED" in s2_result.upper():
                return {"clip": str(clip_path), "profile": profile, "voice": voice,
                        "status": "completed", "result": s2_result,
                        "retries": retry_count}

            # Stage 2 failed -> retry the whole clip
            retry_count += 1
            if retry_count > MAX_RETRIES:
                return {"clip": str(clip_path), "profile": profile, "voice": voice,
                        "status": "s2_failed", "result": s2_result,
                        "retries": retry_count - 1}
            profile = next_retry_profile(ctx)
            tag = profile
            log(tag, f"[multi_speaker] Stage 2 retry {retry_count}/{MAX_RETRIES} "
                     f"for {clip_path.name}")
            continue

        except Interrupted:
            return {"clip": str(clip_path), "profile": profile, "voice": voice,
                    "status": "interrupted", "result": "interrupted",
                    "retries": retry_count}
        except Exception as e:
            retry_count += 1
            last_result = str(e)
            if retry_count > MAX_RETRIES:
                return {"clip": str(clip_path), "profile": profile, "voice": voice,
                        "status": "error", "result": str(e),
                        "retries": retry_count - 1}
            profile = next_retry_profile(ctx)
            tag = profile
            log(tag, f"[multi_speaker] Error, retry {retry_count}/{MAX_RETRIES} "
                     f"for {clip_path.name}: {e}")
            continue

    return {"clip": str(clip_path), "profile": profile, "voice": voice,
            "status": "error", "result": last_result or "max retries exhausted",
            "retries": MAX_RETRIES}


def _build_work_items(speakers, voice_assignment, ctx):
    """Build (profile, clip, out_name, voice) tuples. Warns on unassigned speakers."""
    work_items = []
    for speaker, clips in speakers.items():
        voice = voice_assignment.get(speaker)
        if not voice:
            print(f"[multi_speaker] WARNING: no voice assigned for '{speaker}', "
                  f"skipping {len(clips)} clip(s)")
            continue
        for clip in clips:
            profile = next_retry_profile(ctx)
            out_name = clip.stem + ".mp3"
            work_items.append((profile, clip, out_name, voice))
    return work_items


def run_multi_speaker_dub(clips_dir: str, voice_assignment: Dict[str, str],
                          job, output_dir: Optional[str] = None,
                          max_workers: int = 2,
                          storage=None, browser=None) -> dict:
    """Run multi-speaker dubbing on all clips in a directory.

    Args:
        clips_dir: path to folder containing speaker-labeled clips
        voice_assignment: {speaker_label: voice_actor_name}
        job: JobConfig (source, target, speaker will be overridden per clip)
        output_dir: where to save dubbed output (optional)
        max_workers: parallel browser instances
        storage: IStorage adapter
        browser: IBrowser adapter

    Returns:
        {"total": int, "completed": int, "failed": int, "failed_clips": [...],
         "output_dir": str, "results": List[dict]}
    """
    folder = Path(clips_dir)
    if not folder.exists():
        raise FileNotFoundError(f"Clips directory not found: {folder}")

    speakers = detect_speakers(folder)
    if not speakers:
        raise ValueError(f"No clips found in {folder}")

    if output_dir:
        out = Path(output_dir)
    else:
        out = folder.parent / "dubbed"
    out.mkdir(parents=True, exist_ok=True)

    ctx = RunContext(job=job)
    work_items = _build_work_items(speakers, voice_assignment, ctx)

    print(f"\n=== Multi-Speaker Dub: {len(work_items)} clip(s), "
          f"{len(speakers)} speaker(s), max_workers={max_workers}, "
          f"retries={MAX_RETRIES} ===", flush=True)

    results = _run_pool(work_items, job, storage, browser, max_workers)

    completed = sum(1 for r in results if r["status"] == "completed")
    failed_results = [r for r in results if r["status"] != "completed"]
    failed = len(failed_results)

    print(f"\n=== Multi-Speaker Dub Complete: {completed}/{len(results)} dubbed, "
          f"{failed} failed ===", flush=True)

    if failed_results:
        print("  Failed clips:", flush=True)
        for r in failed_results:
            print(f"    - {Path(r['clip']).name}: {r['status']}", flush=True)

    return {
        "total": len(results),
        "completed": completed,
        "failed": failed,
        "failed_clips": [r["clip"] for r in failed_results],
        "output_dir": str(out),
        "results": results,
    }


def _run_pool(work_items, job, storage, browser, max_workers):
    """Execute all work items in a bounded thread pool."""
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {
            ex.submit(_dub_single_clip, profile, clip, out_name, job, voice, storage, browser):
            (profile, clip)
            for profile, clip, out_name, voice in work_items
        }
        for fut in as_completed(futs):
            try:
                res = fut.result()
                results.append(res)
                clip_name = Path(res["clip"]).name
                retries = res.get("retries", 0)
                suffix = f" (after {retries} retr{'y' if retries == 1 else 'ies'})" if retries else ""
                print(f"  [{res['voice']}] {clip_name}: {res['status']}{suffix}", flush=True)
            except Exception as e:
                profile, clip = futs[fut]
                results.append({"clip": str(clip), "profile": profile,
                                "status": "error", "result": str(e), "retries": 0})
    return results


def retry_failed_clips(failed_clips: List[str], voice_assignment: Dict[str, str],
                       job, output_dir: Optional[str] = None,
                       max_workers: int = 2,
                       storage=None, browser=None) -> dict:
    """Manually re-run a specific set of failed clips.

    Lets the GUI offer a 'Retry Failed' button after a run, matching the old
    single-speaker behavior where you could re-attempt leftovers.

    Args:
        failed_clips: list of clip file paths (from a prior run's 'failed_clips')
        voice_assignment: {speaker_label: voice_actor_name}
        job, output_dir, max_workers, storage, browser: same as run_multi_speaker_dub
    """
    from features.multi_speaker.detection import speaker_from_filename

    if not failed_clips:
        print("[multi_speaker] No failed clips to retry.", flush=True)
        return {"total": 0, "completed": 0, "failed": 0, "failed_clips": [], "results": []}

    ctx = RunContext(job=job)
    work_items = []
    for clip_str in failed_clips:
        clip = Path(clip_str)
        if not clip.exists():
            print(f"[multi_speaker] Skipping missing clip: {clip}", flush=True)
            continue
        speaker = speaker_from_filename(clip)
        voice = voice_assignment.get(speaker)
        if not voice:
            # Fall back to first assigned voice if speaker label drifted
            voice = next(iter(voice_assignment.values()), None) if voice_assignment else None
        if not voice:
            print(f"[multi_speaker] No voice for '{speaker}', skipping {clip.name}", flush=True)
            continue
        profile = next_retry_profile(ctx)
        work_items.append((profile, clip, clip.stem + ".mp3", voice))

    print(f"\n=== Retry Failed: {len(work_items)} clip(s), retries={MAX_RETRIES} ===",
          flush=True)

    results = _run_pool(work_items, job, storage, browser, max_workers)

    completed = sum(1 for r in results if r["status"] == "completed")
    failed_results = [r for r in results if r["status"] != "completed"]

    print(f"\n=== Retry Complete: {completed}/{len(results)} dubbed, "
          f"{len(failed_results)} still failed ===", flush=True)

    return {
        "total": len(results),
        "completed": completed,
        "failed": len(failed_results),
        "failed_clips": [r["clip"] for r in failed_results],
        "output_dir": output_dir,
        "results": results,
    }
