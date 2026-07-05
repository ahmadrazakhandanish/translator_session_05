"""Transcript Splitter Plugin: split long turns into translation-ready chunks."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


SPLIT_REQUESTED = "split.requested"
SPLIT_COMPLETED = "split.completed"
SPLIT_FAILED = "split.failed"


class TranscriptSplitterPlugin(FeaturePlugin):
    @property
    def name(self):
        return "transcript_splitter"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(SPLIT_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {"clean_json": str, "output_path": str (optional), "mode": "sentence"|"duration"}"""
        from features.transcript_splitter.logic import run_split
        try:
            result = run_split(
                clean_json_path=data["clean_json"],
                output_path=data.get("output_path"),
                mode=data.get("mode", "sentence"),
            )
            self._ctx.event_bus.publish(SPLIT_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(SPLIT_FAILED, {
                "error": str(e),
                "clean_json": data.get("clean_json"),
            })
