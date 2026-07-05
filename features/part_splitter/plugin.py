"""Part Splitter Plugin: split long videos into 9min parts for transcription."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


PART_SPLIT_REQUESTED = "part_split.requested"
PART_SPLIT_COMPLETED = "part_split.completed"
PART_SPLIT_FAILED = "part_split.failed"


class PartSplitterPlugin(FeaturePlugin):
    @property
    def name(self):
        return "part_splitter"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(PART_SPLIT_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {"media_path": str, "output_dir": str, "part_number": int (optional)}"""
        from features.part_splitter.logic import run_part_split
        try:
            result = run_part_split(
                media_path=data["media_path"],
                output_dir=data.get("output_dir"),
                part_number=data.get("part_number"),
            )
            self._ctx.event_bus.publish(PART_SPLIT_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(PART_SPLIT_FAILED, {
                "error": str(e),
                "media_path": data.get("media_path"),
            })
