"""Notification Feature Plugin: Desktop toast on pipeline completion."""
import sys
from core.plugin_base import FeaturePlugin
from core.app_context import AppContext
from core import events


class NotificationPlugin(FeaturePlugin):
    @property
    def name(self):
        return "notification"

    def initialize(self, ctx: AppContext):
        ctx.event_bus.subscribe(events.PIPELINE_COMPLETED, self._notify)
        ctx.event_bus.subscribe(events.PIPELINE_INTERRUPTED, self._notify_interrupt)

    def _notify(self, data):
        self._send_toast("Maestra: All Done!", data.get("message", "Pipeline completed."))

    def _notify_interrupt(self, data):
        self._send_toast("Maestra: Interrupted", "Re-run with --resume to continue.")

    def _send_toast(self, title, msg):
        if sys.platform != "win32":
            return
        try:
            import subprocess
            ps = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
                "ContentType = WindowsRuntime] > $null; "
                "$t = [Windows.UI.Notifications.ToastNotificationManager]::"
                "GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
                "$n = $t.GetElementsByTagName('text'); "
                f"$n.Item(0).AppendChild($t.CreateTextNode('{title}')) > $null; "
                f"$n.Item(1).AppendChild($t.CreateTextNode('{msg}')) > $null; "
                "$toast = [Windows.UI.Notifications.ToastNotification]::new($t); "
                "[Windows.UI.Notifications.ToastNotificationManager]::"
                "CreateToastNotifier('Maestra Voiceover').Show($toast)"
            )
            subprocess.Popen(["powershell", "-WindowStyle", "Hidden", "-Command", ps],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONINFORMATION)
            except Exception:
                pass
