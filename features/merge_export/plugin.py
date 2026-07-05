"""Merge & Combine Feature Plugin: stitches translated chunks back together,
optionally muxing them onto the original video."""
from pathlib import Path
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext
from core import events


class MergeExportPlugin(FeaturePlugin):
    @property
    def name(self):
        return "merge_export"

    def initialize(self, ctx: AppContext):
        self._ctx = ctx
        self._media = ctx.get_adapter("media_merge")
        ctx.event_bus.subscribe(events.MERGE_REQUESTED, self._handle_merge)
        ctx.event_bus.subscribe(events.MERGE_COMBINE_REQUESTED, self._handle_merge_combine)

    def _handle_merge(self, data):
        """data = {"folder": str, "out_path": str (optional)}"""
        from features.merge_export.logic import run_merge_feature
        try:
            out = run_merge_feature(Path(data["folder"]), self._media, data.get("out_path"))
            self._ctx.event_bus.publish(events.MERGE_COMPLETED, {"out_path": str(out)})
        except Exception as e:
            self._ctx.event_bus.publish(events.MERGE_FAILED, {"error": str(e)})

    def _handle_merge_combine(self, data):
        """data = {"folder": str, "original_path": str, "out_path": str (optional)}"""
        from features.merge_export.logic import run_merge_and_combine_feature
        try:
            out = run_merge_and_combine_feature(
                Path(data["folder"]), Path(data["original_path"]),
                self._media, data.get("out_path"),
            )
            self._ctx.event_bus.publish(events.MERGE_COMBINE_COMPLETED, {"out_path": str(out)})
        except Exception as e:
            self._ctx.event_bus.publish(events.MERGE_COMBINE_FAILED, {"error": str(e)})
