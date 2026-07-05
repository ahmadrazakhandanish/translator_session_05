"""Transcriber Plugin: upload audio to screenapp.io, get raw transcript."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


TRANSCRIBE_REQUESTED = "transcribe.requested"
TRANSCRIBE_COMPLETED = "transcribe.completed"
TRANSCRIBE_FAILED = "transcribe.failed"


class TranscriberPlugin(FeaturePlugin):
    @property
    def name(self):
        return "transcriber"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        ctx.event_bus.subscribe(TRANSCRIBE_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {"audio_path": str, "output_dir": str}"""
        from features.transcriber.logic import run_transcribe
        try:
            result = run_transcribe(
                audio_path=data["audio_path"],
                output_dir=data.get("output_dir"),
            )
            self._ctx.event_bus.publish(TRANSCRIBE_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(TRANSCRIBE_FAILED, {
                "error": str(e),
                "audio_path": data.get("audio_path"),
            })
