"""Stage 2 Feature Plugin: Poll for dubbed audio URL and download."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext
from core import events


class Stage2Plugin(FeaturePlugin):
    @property
    def name(self):
        return "stage2_poll"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        self._storage = ctx.get_adapter("storage")
        self._browser = ctx.get_adapter("browser")
        ctx.event_bus.subscribe(events.STAGE2_STARTED, self._handle_stage2)

    def _handle_stage2(self, data):
        """data = {"profile": str, "out_filename": str}"""
        from features.stage2_poll.logic import run_stage2
        result = run_stage2(
            profile=data["profile"],
            out_filename=data.get("out_filename"),
            storage=self._storage,
            browser=self._browser,
        )
        if "COMPLETED" in result:
            self._ctx.event_bus.publish(events.STAGE2_COMPLETED, {
                "profile": data["profile"], "result": result
            })
        else:
            self._ctx.event_bus.publish(events.STAGE2_FAILED, {
                "profile": data["profile"], "result": result
            })
