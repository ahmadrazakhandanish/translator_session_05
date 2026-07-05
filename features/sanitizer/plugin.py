"""Sanitizer Plugin: parse raw transcript into structured speaker turns."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext
from core import events


SANITIZE_REQUESTED = "sanitize.requested"
SANITIZE_COMPLETED = "sanitize.completed"
SANITIZE_FAILED = "sanitize.failed"


class SanitizerPlugin(FeaturePlugin):
    @property
    def name(self):
        return "sanitizer"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(SANITIZE_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {"transcript_path": str, "output_dir": str}"""
        from features.sanitizer.logic import run_sanitize
        try:
            result = run_sanitize(
                transcript_path=data["transcript_path"],
                output_dir=data.get("output_dir"),
            )
            self._ctx.event_bus.publish(SANITIZE_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(SANITIZE_FAILED, {
                "error": str(e),
                "transcript_path": data.get("transcript_path"),
            })
