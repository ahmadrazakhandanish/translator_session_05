"""PreTranslation Plugin: orchestrates sanitize -> split -> media_split chain."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


PRETRANSLATION_REQUESTED = "pretranslation.requested"
PRETRANSLATION_COMPLETED = "pretranslation.completed"
PRETRANSLATION_FAILED = "pretranslation.failed"


class PreTranslationPlugin(FeaturePlugin):
    @property
    def name(self):
        return "pretranslation"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(PRETRANSLATION_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {
            "transcript_path": str,
            "media_path": str,
            "output_dir": str (optional),
            "split_mode": "sentence"|"duration" (optional),
            "workers": int (optional),
        }"""
        from features.pretranslation.logic import run_pretranslation
        try:
            result = run_pretranslation(
                transcript_path=data["transcript_path"],
                media_path=data["media_path"],
                output_dir=data.get("output_dir"),
                split_mode=data.get("split_mode", "sentence"),
                workers=data.get("workers", 8),
            )
            self._ctx.event_bus.publish(PRETRANSLATION_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(PRETRANSLATION_FAILED, {
                "error": str(e),
                "transcript_path": data.get("transcript_path"),
                "media_path": data.get("media_path"),
            })
