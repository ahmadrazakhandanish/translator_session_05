"""All event type constants used across features.
Features subscribe/publish using these strings."""

# --- Pipeline lifecycle ---
PIPELINE_STARTED = "pipeline.started"
PIPELINE_COMPLETED = "pipeline.completed"
PIPELINE_INTERRUPTED = "pipeline.interrupted"

# --- Stage 1 ---
STAGE1_STARTED = "stage1.started"
STAGE1_COMPLETED = "stage1.completed"
STAGE1_FAILED = "stage1.failed"

# --- Stage 2 ---
STAGE2_STARTED = "stage2.started"
STAGE2_COMPLETED = "stage2.completed"
STAGE2_FAILED = "stage2.failed"

# --- Chunk lifecycle ---
CHUNK_DUBBED = "chunk.dubbed"
CHUNK_MISSING = "chunk.missing"
ALL_CHUNKS_DUBBED = "all_chunks.dubbed"
CHUNK_STATE_CHANGED = "chunk.state_changed"  # v4.2.0: fired on every actor state transition

# --- Cleanup ---
CLEANUP_REQUESTED = "cleanup.requested"
CLEANUP_COMPLETED = "cleanup.completed"

# --- Notification ---
NOTIFY_USER = "notify.user"

# --- Merge / Combine (features/merge_export) ---
MERGE_REQUESTED = "merge.requested"
MERGE_COMPLETED = "merge.completed"
MERGE_FAILED = "merge.failed"
MERGE_COMBINE_REQUESTED = "merge_combine.requested"
MERGE_COMBINE_COMPLETED = "merge_combine.completed"
MERGE_COMBINE_FAILED = "merge_combine.failed"
