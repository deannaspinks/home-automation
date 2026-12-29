"""Read-only Aiko Services Dashboard page for the IkeaLights Actor.

Usage
~~~~~
  PYTHONPATH=. aiko_dashboard \\
      -p aiko_services.ide.tui.dashboard.plugins \\
      -p dashboard_plugin

Select ikea_lights and press S. D returns to the Dashboard.

Design (P3, P5, P6, P7)
~~~~~~
The page draws the Dashboard ECConsumer replica. It sends no lamp
commands. Hub I/O stays on the Actor. Presentation shell: ADR-022.
"""

from __future__ import annotations

from typing import Any

from asciimatics.event import KeyboardEvent
from asciimatics.widgets import Label, Layout, MultiColumnListBox, PopUpDialog

from aiko_services.ide.tui.dashboard import LogUI, ServiceFrame

__all__ = ["IkeaLightsFrame", "IkeaLightsPage", "plugins"]

RESERVED_KEYS = frozenset("D?xX")


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _sorted_rows(group: Any) -> list[dict[str, Any]]:
    rows = [row for row in _as_dict(group).values() if isinstance(row, dict)]
    return sorted(rows, key=lambda row: str(row.get("name") or row.get("id") or ""))


def _light_look(row: dict[str, Any]) -> str:
    hue = row.get("hue")
    kelvin = row.get("kelvin")
    if hue is not None and hue != "":
        return f"hue {hue}"
    if kelvin is not None and kelvin != "":
        return f"{kelvin} K"
    return "-"


def _light_status(row: dict[str, Any]) -> str:
    if not _truthy(row.get("reachable", True)):
        power = "unreachable"
    else:
        power = "on" if _truthy(row.get("on")) else "off"
    brightness = row.get("brightness")
    level = f"{brightness}%" if brightness is not None and brightness != "" else "-"
    return f"{power}  {level}  {_light_look(row)}"


def _remote_status(row: dict[str, Any]) -> str:
    battery = row.get("battery")
    charge = f"battery {battery}%" if battery is not None and battery != "" else "battery -"
    if not _truthy(row.get("reachable", True)):
        return f"{charge}  unreachable"
    return charge


def _event_text(event: Any) -> str:
    if not isinstance(event, dict):
        return "-"
    name = event.get("name") or "-"
    detail = event.get("click") or event.get("type") or ""
    return f"{name} {detail}".strip()


class IkeaLightsPage:
    """Replica in, rows out. No terminal and no network."""

    def action(self, key_code: int) -> tuple[str, ...] | None:
        if key_code < 0 or key_code > 0x10FFFF:
            return None
        character = chr(key_code)
        if character in RESERVED_KEYS:
            return None
        if character == "H":
            return ("help",)
        return None

    def rows(self, cache: dict[str, Any] | None) -> list[tuple[str, str]]:
        if not cache:
            return [("waiting", "for this Service's shared state")]
        lights = _sorted_rows(cache.get("lights"))
        remotes = _sorted_rows(cache.get("remotes"))
        rows: list[tuple[str, str]] = [("Lights", "")]
        if lights:
            for row in lights:
                name = str(row.get("name") or row.get("id") or "?")
                rows.append((f"  {name}", _light_status(row)))
        else:
            rows.append(("  (none)", ""))
        rows.append(("Remotes", ""))
        if remotes:
            for row in remotes:
                name = str(row.get("name") or row.get("id") or "?")
                rows.append((f"  {name}", _remote_status(row)))
        else:
            rows.append(("  (none)", ""))
        listening = "yes" if _truthy(cache.get("listening")) else "no"
        rows.append(("listening", listening))
        rows.append(("last event", _event_text(cache.get("event"))))
        rows.append(("last error", str(cache.get("last_error") or "-")))
        return rows

    def legend(self, cache: dict[str, Any] | None) -> str:
        cache = cache or {}
        listening = "yes" if _truthy(cache.get("listening")) else "no"
        error = cache.get("last_error") or "-"
        return f"listening: {listening}   last error: {error}   H help   D back"

    @staticmethod
    def help_text() -> str:
        return (
            " Help   IkeaLights\n"
            " ----   ----------\n"
            " H      This help\n"
            " D      Back to the Dashboard\n"
            " x      Exit\n"
            "\n"
            " This page is read-only. Lamp commands stay on the CLI\n"
            " and the Actor. Confirm a change by watching this page."
        )


class IkeaLightsFrame(ServiceFrame):
    """House view, status line, and the Actor process log."""

    def __init__(self, screen: Any, dashboard: Any) -> None:
        super().__init__(screen, dashboard, name="ikea_lights_frame")
        self.page = IkeaLightsPage()
        self.topic_path = None
        view_height = max(8, (screen.height - 5) * 3 // 4)
        layout = Layout([1])
        self.add_layout(layout)
        self.view_widget = MultiColumnListBox(
            view_height,
            ["<22", "<0"],
            options=[],
            titles=["Name", "State"],
        )
        layout.add_widget(self.view_widget)
        layout = Layout([1])
        self.add_layout(layout)
        self.legend = Label("", height=1)
        layout.add_widget(self.legend)
        self.log_ui = LogUI(self)
        self.fix()

    def _cache(self) -> dict[str, Any]:
        consumer = self.dashboard.ec_consumer
        return consumer.cache if consumer is not None else {}

    def _service_frame_start(self, service: Any, service_ec_consumer: Any) -> None:
        topic_path = service[0]
        if topic_path == self.topic_path:
            return
        self.topic_path = topic_path
        self.log_ui._service_frame_start(service, service_ec_consumer)

    def _service_frame_stop(self, service: Any) -> None:
        if self.topic_path is None:
            return
        self.log_ui._service_frame_stop(service)
        self.topic_path = None

    def process_event(self, event: Any) -> Any:
        if isinstance(event, KeyboardEvent):
            action = self.page.action(event.key_code)
            if action is not None:
                if action[0] == "help":
                    self.scene.add_effect(
                        PopUpDialog(
                            self._screen,
                            self.page.help_text(),
                            ["OK"],
                            theme="nice",
                        ),
                    )
                return None
        self.log_ui.process_event(event)
        return super().process_event(event)

    def _update(self, frame_no: int) -> None:
        super()._update(frame_no)
        cache = self._cache()
        rows = self.page.rows(cache)
        self.view_widget.options = [(list(row), index) for index, row in enumerate(rows)]
        self.legend.text = self.page.legend(cache)
        self.log_ui._update(frame_no)


plugins = {"ikea_lights": IkeaLightsFrame}
