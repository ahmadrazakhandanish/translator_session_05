"""Stage 1 Feature Plugin: Upload chunk, select language/voice, confirm."""
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext
from core import events


class Stage1Plugin(FeaturePlugin):
    @property
    def name(self):
        return "stage1_upload"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        self._storage = ctx.get_adapter("storage")
        self._browser = ctx.get_adapter("browser")
        # Subscribe to pipeline requesting stage1
        ctx.event_bus.subscribe(events.STAGE1_STARTED, self._handle_stage1)

    def _handle_stage1(self, data):
        """data = {"profile": str, "file_path": str, "job": JobConfig}"""
        from features.stage1_upload.logic import run_stage1
        result = run_stage1(
            profile=data["profile"],
            file_path=data["file_path"],
            job=data["job"],
            storage=self._storage,
            browser=self._browser,
        )
        if "COMPLETED" in result:
            self._ctx.event_bus.publish(events.STAGE1_COMPLETED, {
                "profile": data["profile"], "result": result
            })
        else:
            self._ctx.event_bus.publish(events.STAGE1_FAILED, {
                "profile": data["profile"], "result": result
            })
