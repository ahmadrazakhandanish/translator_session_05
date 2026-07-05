"""Multi-Speaker Plugin: dub clips with per-speaker voice assignment."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext


MULTI_SPEAKER_REQUESTED = "multi_speaker.requested"
MULTI_SPEAKER_COMPLETED = "multi_speaker.completed"
MULTI_SPEAKER_FAILED = "multi_speaker.failed"


class MultiSpeakerPlugin(FeaturePlugin):
    @property
    def name(self):
        return "multi_speaker"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        self._storage = ctx.get_adapter("storage")
        self._browser = ctx.get_adapter("browser")
        ctx.event_bus.subscribe(MULTI_SPEAKER_REQUESTED, self._handle)

    def _handle(self, data):
        """data = {
            "clips_dir": str,
            "voice_assignment": {speaker: voice_actor},
            "job": JobConfig,
            "output_dir": str,
            "max_workers": int,
        }"""
        from features.multi_speaker.logic import run_multi_speaker_dub
        try:
            result = run_multi_speaker_dub(
                clips_dir=data["clips_dir"],
                voice_assignment=data["voice_assignment"],
                job=data["job"],
                output_dir=data.get("output_dir"),
                max_workers=data.get("max_workers", 2),
                storage=self._storage,
                browser=self._browser,
            )
            self._ctx.event_bus.publish(MULTI_SPEAKER_COMPLETED, result)
        except Exception as e:
            self._ctx.event_bus.publish(MULTI_SPEAKER_FAILED, {
                "error": str(e),
                "clips_dir": data.get("clips_dir"),
            })
