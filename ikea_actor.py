"""IKEA lights as an Aiko Services Actor. Wraps discover / control / status."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable
from threading import Thread
from typing import Any

import aiko_services as aiko
from control import UnsupportedError, control
from discover import (
    AmbiguousDeviceError,
    DeviceNotFoundError,
    HubError,
    connect,
    discover as list_snapshots,
    find,
)
from mocks import MockHub
from status import (
    parse_hub_message,
    remote_names_by_id,
    select_remotes,
    status as read_status,
)

ACTOR_NAME = "ikea_lights"
PROTOCOL = f"{aiko.SERVICE_PROTOCOL_AIKO}/ikea_lights:0"
_CLICKS = frozenset({"singlePress", "doublePress", "longPress"})
_STYRBAR_BUTTONS = frozenset({"on", "off", "left", "right"})


def service_filter() -> aiko.ServiceFilter:
    """Find IkeaLights by Service name — no hard-coded host or topic (P5)."""
    return aiko.ServiceFilter("*", ACTOR_NAME, "*", "*", "*", "*")


def run_command(command_handler: Callable[[IkeaLights], None]) -> None:
    """Discover IkeaLights and invoke a one-way command, then exit (P1, P5)."""
    aiko.do_command(
        IkeaLights,
        service_filter(),
        command_handler,
        terminate=True,
    )
    aiko.process.run()


def _optional(value: Any) -> Any:
    if value in (None, "nil", ""):
        return None
    return value


def _number(value: Any, converter: type) -> Any:
    optional = _optional(value)
    if optional is None:
        return None
    return converter(optional)


_ERROR_LIMIT = 120
_HUB_ERRORS = (
    AmbiguousDeviceError,
    DeviceNotFoundError,
    HubError,
    UnsupportedError,
    OSError,
    ValueError,
)


def share_key(device_id: Any) -> str:
    """Share paths split on '.', so a device id cannot keep that character."""
    return str(device_id).replace(".", "_")


def house_from_rows(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    lights: dict[str, dict[str, Any]] = {}
    remotes: dict[str, dict[str, Any]] = {}
    for row in rows:
        device_id = row.get("id")
        if not device_id:
            continue
        key = share_key(device_id)
        kind = row.get("kind")
        if kind == "light":
            lights[key] = row
        elif kind == "remote":
            remotes[key] = row
    return lights, remotes


class IkeaLights(aiko.Actor):
    aiko.Interface.default("IkeaLights", "ikea_actor.IkeaLightsImpl")

    @abstractmethod
    def discover(self, kind: Any = "nil") -> None: ...

    @abstractmethod
    def refresh(self, name: Any = "nil", device_id: Any = "nil") -> None: ...

    @abstractmethod
    def on(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        hue: Any = "nil",
        saturation: Any = "nil",
        brightness: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def off(self, name: Any = "nil", device_id: Any = "nil") -> None: ...

    @abstractmethod
    def toggle(self, name: Any = "nil", device_id: Any = "nil") -> None: ...

    @abstractmethod
    def colour(
        self,
        hue: Any = "nil",
        saturation: Any = "nil",
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def dim(
        self,
        brightness: Any,
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def white(
        self,
        kelvin: Any = "nil",
        brightness: Any = "nil",
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def listen(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        raw: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def stop_listen(self) -> None: ...

    @abstractmethod
    def press(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        click: Any = "singlePress",
        button: Any = "nil",
    ) -> None: ...

    @abstractmethod
    def dial(
        self,
        brightness: Any,
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None: ...


class IkeaLightsImpl(IkeaLights):
    def __init__(self, context: Any, hub: Any | None = None) -> None:
        context.set_protocol(PROTOCOL)
        context.call_init(self, "Actor", context)
        self.hub = hub if hub is not None else connect()
        self._listen_thread: Thread | None = None
        self.ec_producer.update("device", None)
        self.ec_producer.update("devices", [])
        self.ec_producer.update("lights", {})
        self.ec_producer.update("remotes", {})
        self.ec_producer.update("listening", False)
        self.ec_producer.update("event", None)
        self.ec_producer.update("last_error", "-")
        # Observation is subscription (P3): publish the house before any client asks.
        self.discover()

    def discover(self, kind: Any = "nil") -> None:
        try:
            rows = list_snapshots(hub=self.hub)
        except _HUB_ERRORS as exc:
            self._fail("discover", exc)
            return
        kind_name = _optional(kind)
        shown = [row for row in rows if row.get("kind") == kind_name] if kind_name else rows
        lights, remotes = house_from_rows(rows)
        self.ec_producer.update("devices", shown)
        self.ec_producer.update("lights", lights)
        self.ec_producer.update("remotes", remotes)
        self.ec_producer.update("last_error", "-")
        self.logger.info(f"discover: {len(rows)} device(s)")

    def refresh(self, name: Any = "nil", device_id: Any = "nil") -> None:
        try:
            row = read_status(
                name=_optional(name),
                device_id=_optional(device_id),
                hub=self.hub,
            )
        except _HUB_ERRORS as exc:
            self._fail("refresh", exc)
            return
        self._publish(row)

    def on(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        hue: Any = "nil",
        saturation: Any = "nil",
        brightness: Any = "nil",
    ) -> None:
        self._act(
            "on",
            name=name,
            device_id=device_id,
            hue=_number(hue, float),
            saturation=_number(saturation, float),
            brightness=_number(brightness, int),
        )

    def off(self, name: Any = "nil", device_id: Any = "nil") -> None:
        self._act("off", name=name, device_id=device_id)

    def toggle(self, name: Any = "nil", device_id: Any = "nil") -> None:
        self._act("toggle", name=name, device_id=device_id)

    def colour(
        self,
        hue: Any = "nil",
        saturation: Any = "nil",
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None:
        self._act(
            "colour",
            name=name,
            device_id=device_id,
            hue=_number(hue, float),
            saturation=_number(saturation, float),
        )

    def dim(
        self,
        brightness: Any,
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None:
        self._act(
            "dim",
            name=name,
            device_id=device_id,
            brightness=_number(brightness, int),
        )

    def white(
        self,
        kelvin: Any = "nil",
        brightness: Any = "nil",
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None:
        self._act(
            "white",
            name=name,
            device_id=device_id,
            kelvin=_number(kelvin, int),
            brightness=_number(brightness, int),
        )

    def listen(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        raw: Any = "nil",
    ) -> None:
        if self.share.get("listening"):
            self.stop_listen()
        target_name = _optional(name)
        target_id = _optional(device_id)
        raw_flag = bool(_optional(raw))
        try:
            remotes = select_remotes(
                self.hub,
                name=target_name,
                device_id=target_id,
            )
        except DeviceNotFoundError as exc:
            self._fail("listen", exc)
            return
        names_by_id = remote_names_by_id(remotes)
        self.ec_producer.update("event", None)
        self.ec_producer.update("listening", True)
        self.logger.info("listen: started")

        def worker() -> None:
            def on_message(_ws: Any, message: str) -> None:
                event = parse_hub_message(
                    message,
                    names_by_id,
                    raw=raw_flag,
                )
                if event is None:
                    return
                self._post_message(
                    aiko.ActorTopic.IN,
                    "_on_remote_event",
                    [event],
                )

            def on_error(_ws: Any, error: Any) -> None:
                self._post_message(
                    aiko.ActorTopic.IN,
                    "_on_listen_error",
                    [str(error)],
                )

            try:
                self.hub.create_event_listener(
                    on_message=on_message,
                    on_error=on_error,
                )
            finally:
                self._post_message(aiko.ActorTopic.IN, "_on_listen_stopped", [])

        self._listen_thread = Thread(
            target=worker,
            name="ikea-listen",
            daemon=True,
        )
        self._listen_thread.start()

    def stop_listen(self) -> None:
        self.hub.stop_event_listener()
        self.logger.info("listen: stop requested")

    def press(
        self,
        name: Any = "nil",
        device_id: Any = "nil",
        click: Any = "singlePress",
        button: Any = "nil",
    ) -> None:
        hub = self._mock_hub("press")
        if hub is None:
            return
        click_value = _optional(click) or "singlePress"
        if click_value not in _CLICKS:
            self.logger.error(
                "press: click must be singlePress, doublePress, or longPress",
            )
            return
        remote = self._remote_target("press", name=name, device_id=device_id)
        if remote is None:
            return
        button_value = _optional(button)
        if button_value is not None:
            if button_value not in _STYRBAR_BUTTONS:
                self.logger.error("press: button must be on, off, left, or right")
                return
            if _remote_model(remote) != "STYRBAR":
                self.logger.error("press: button is only valid for STYRBAR")
                return
        message = hub.press(remote.id, str(click_value))
        names_by_id = {
            remote.id: remote.attributes.custom_name or remote.id,
        }
        event = parse_hub_message(message, names_by_id)
        if event is None:
            self.logger.error("press: mock hub produced no remotePressEvent")
            return
        self._on_remote_event(event)

    def dial(
        self,
        brightness: Any,
        name: Any = "nil",
        device_id: Any = "nil",
    ) -> None:
        hub = self._mock_hub("dial")
        if hub is None:
            return
        try:
            level = _number(brightness, int)
        except (TypeError, ValueError):
            self.logger.error("dial: brightness must be an integer from 1 to 100")
            return
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 100:
            self.logger.error("dial: brightness must be an integer from 1 to 100")
            return
        remote = self._remote_target("dial", name=name, device_id=device_id)
        if remote is None:
            return
        if _remote_model(remote) != "BILRESA":
            self.logger.error("dial: only BILRESA accepts a dial turn")
            return
        self._on_remote_event(hub.dial(remote.id, level))

    def _on_remote_event(self, event: dict[str, Any]) -> None:
        self.ec_producer.update("event", event)
        if "raw" in event:
            self.logger.info("event: raw message")
            return
        detail = event.get("click") or event.get("type") or ""
        self.logger.info(f"event: {event.get('name')} {detail}")

    def _on_listen_error(self, error: str) -> None:
        self._fail("listen", error)

    def _on_listen_stopped(self) -> None:
        self._listen_thread = None
        self.ec_producer.update("listening", False)
        self.logger.info("listen: stopped")

    def _mock_hub(self, command: str) -> MockHub | None:
        if isinstance(self.hub, MockHub):
            return self.hub
        self.logger.error(
            f"{command}: allowed only on the mock hub. "
            "Remotes are inputs and cannot be pressed through DIRIGERA.",
        )
        return None

    def _remote_target(self, command: str, *, name: Any, device_id: Any) -> Any | None:
        try:
            device, kind = find(
                self.hub,
                name=_optional(name),
                device_id=_optional(device_id),
            )
        except (DeviceNotFoundError, AmbiguousDeviceError) as exc:
            self.logger.error(f"{command}: {exc}")
            return None
        if kind != "remote":
            label = device.attributes.custom_name or device.id
            self.logger.error(f"{command}: {label} is a light. Remotes are inputs.")
            return None
        return device

    def _act(self, action: str, *, name: Any, device_id: Any, **options: Any) -> None:
        kwargs = {key: value for key, value in options.items() if value is not None}
        try:
            row = control(
                action,
                name=_optional(name),
                device_id=_optional(device_id),
                hub=self.hub,
                **kwargs,
            )
        except _HUB_ERRORS as exc:
            self._fail(action, exc)
            return
        self._publish(row)

    def _publish(self, row: dict[str, Any]) -> None:
        self.ec_producer.update("device", row)
        device_id = row.get("id")
        kind = row.get("kind")
        if device_id:
            key = share_key(device_id)
            if kind == "light":
                self.ec_producer.update(f"lights.{key}", row)
            elif kind == "remote":
                self.ec_producer.update(f"remotes.{key}", row)
        self.ec_producer.update("last_error", "-")
        self.logger.info(f"{row.get('kind', 'device')}: {row.get('name')}")

    def _fail(self, where: str, error: Any) -> None:
        message = f"{where}: {error}"[:_ERROR_LIMIT]
        self.ec_producer.update("last_error", message)
        self.logger.error(message)


def _remote_model(remote: Any) -> str:
    model = getattr(remote.attributes, "model", "") or ""
    if model:
        return str(model).upper()
    return str(remote.attributes.custom_name or remote.id).upper()


def create_actor(*, hub: Any | None = None) -> IkeaLights:
    init_args = aiko.actor_args(ACTOR_NAME, protocol=PROTOCOL)
    if hub is not None:
        init_args["hub"] = hub
    return aiko.compose_instance(IkeaLightsImpl, init_args)


def start(*, hub: Any | None = None) -> None:
    create_actor(hub=hub)
    aiko.process.run()


if __name__ == "__main__":
    start()
