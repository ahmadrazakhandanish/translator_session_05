"""Media Splitter Plugin: cut source media into per-turn audio clips using ffmpeg."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


MEDIA_SPLIT_REQUESTED = "media_split.requested"
MEDIA_SPLIT_COMPLETED = "media_split.completed"
MEDIA_SPLIT_FAILED = "media_split.failed"


class MediaSplitterPlugin(FeaturePlugin):
    @property
    def name(self):
        return "media_splitter"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(MEDIA_SPLIT_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {"media_path": str, "chunks_json": str, "output_dir": str, "workers": int}"""
        from features.media_splitter.logic import run_media_split
        try:
            result = run_media_split(
                media_path=data["media_path"],
                chunks_json_path=data["chunks_json"],
                output_dir=data.get("output_dir", "clips"),
                workers=data.get("workers", 8),
            )
            self._ctx.event_bus.publish(MEDIA_SPLIT_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(MEDIA_SPLIT_FAILED, {
                "error": str(e),
                "media_path": data.get("media_path"),
            })
