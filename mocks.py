"""In-memory lights, remotes, and hub. Same roles as DIRIGERA, no network."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from interfaces import Hub, Light, OnError, OnMessage, Remote


@dataclass
class LightAttributes:
    custom_name: str
    model: str = ""
    is_on: bool = False
    light_level: int | None = 80
    color_hue: float | None = 60.0
    color_saturation: float | None = 1.0
    color_temperature: int | None = 4000


@dataclass
class RemoteAttributes:
    custom_name: str
    model: str = ""
    battery_percentage: int | None = None
    is_on: bool | None = None


class MockLight(Light):
    """A lamp whose state lives in memory. Control methods update it immediately."""

    def __init__(
        self,
        *,
        device_id: str,
        name: str,
        model: str = "KAJPLATS",
        reachable: bool = True,
        is_on: bool = False,
        brightness: int | None = 80,
        hue: float | None = 60.0,
        saturation: float | None = 1.0,
        kelvin: int | None = 4000,
    ) -> None:
        self._id = device_id
        self._reachable = reachable
        self._attributes = LightAttributes(
            custom_name=name,
            model=model,
            is_on=is_on,
            light_level=brightness,
            color_hue=hue,
            color_saturation=saturation,
            color_temperature=kelvin,
        )

    @property
    def id(self) -> str:
        return self._id

    @property
    def is_reachable(self) -> bool:
        return self._reachable

    @property
    def attributes(self) -> LightAttributes:
        return self._attributes

    def reload(self) -> MockLight:
        return self

    def set_light(self, lamp_on: bool) -> None:
        self._attributes.is_on = lamp_on

    def set_light_level(self, light_level: int) -> None:
        self._attributes.light_level = light_level

    def set_light_color(self, hue: float, saturation: float) -> None:
        self._attributes.color_hue = hue
        self._attributes.color_saturation = saturation

    def set_color_temperature(self, color_temp: int) -> None:
        self._attributes.color_temperature = color_temp


class MockRemote(Remote):
    """A controller with battery and reachability. Button presses are queued on the hub."""

    def __init__(
        self,
        *,
        device_id: str,
        name: str,
        model: str = "STYRBAR",
        reachable: bool = True,
        battery: int | None = 80,
        is_on: bool | None = None,
        relation_id: str | None = None,
    ) -> None:
        self._id = device_id
        self._reachable = reachable
        self._relation_id = relation_id
        self._attributes = RemoteAttributes(
            custom_name=name,
            model=model,
            battery_percentage=battery,
            is_on=is_on,
        )

    @property
    def id(self) -> str:
        return self._id

    @property
    def is_reachable(self) -> bool:
        return self._reachable

    @property
    def relation_id(self) -> str | None:
        return self._relation_id

    @property
    def attributes(self) -> RemoteAttributes:
        return self._attributes

    def reload(self) -> MockRemote:
        return self


class MockHub(Hub):
    """Holds mock lights and remotes.

    ``press`` queues websocket-shaped messages for ``listen``.
    ``dial`` builds a mock share event. Real BILRESA dials emit no DIRIGERA
    websocket events, so ``dial`` does not queue a hub message.
    """

    def __init__(
        self,
        lights: list[Light] | None = None,
        remotes: list[Remote] | None = None,
    ) -> None:
        self._lights = list(lights or [])
        self._remotes = list(remotes or [])
        self._messages: list[str] = []

    def get_lights(self) -> list[Light]:
        return list(self._lights)

    def get_controllers(self) -> list[Remote]:
        return list(self._remotes)

    def press(self, remote_id: str, click_pattern: str = "singlePress") -> str:
        # STYRBAR often reports the same {id}_1 pattern for every button:
        # https://github.com/sanjoyg/dirigera_platform/issues/177
        payload = {
            "type": "remotePressEvent",
            "data": {"id": f"{remote_id}_1", "clickPattern": click_pattern},
        }
        message = json.dumps(payload)
        self._messages.append(message)
        return message

    def dial(self, remote_id: str, brightness: int) -> dict[str, Any]:
        # A BILRESA dial does not emit websocket events:
        # https://github.com/sanjoyg/dirigera_platform/issues/172
        name = remote_id
        for remote in self._remotes:
            if remote.id == remote_id:
                name = remote.attributes.custom_name or remote_id
                break
        return {
            "name": name,
            "type": "dialTurn",
            "id": remote_id,
            "click": f"brightness {brightness}",
        }

    def create_event_listener(
        self,
        on_message: OnMessage | None = None,
        on_error: OnError | None = None,
        **_kwargs: Any,
    ) -> None:
        _ = on_error
        if on_message is None:
            return
        for message in self._messages:
            on_message(None, message)
        self._messages.clear()

    def stop_event_listener(self) -> None:
        return

    @classmethod
    def demo(cls) -> MockHub:
        lights = [
            MockLight(device_id="light-kajplats", name="KAJPLATS"),
            MockLight(
                device_id="light-meeting",
                name="Meeting room",
                is_on=False,
                brightness=80,
                kelvin=4000,
            ),
            MockLight(
                device_id="light-workshop",
                name="Workshop",
                is_on=True,
                brightness=18,
                kelvin=4000,
            ),
            MockLight(
                device_id="light-studio",
                name="Studio",
                is_on=True,
                brightness=80,
                kelvin=2700,
            ),
        ]
        styrbar = MockRemote(device_id="remote-styrbar", name="STYRBAR", battery=87)
        bilresa = MockRemote(
            device_id="remote-bilresa",
            name="BILRESA",
            model="BILRESA",
            battery=50,
        )
        hub = cls(lights=lights, remotes=[styrbar, bilresa])
        hub.press(styrbar.id, "singlePress")
        hub.press(styrbar.id, "doublePress")
        hub.press(styrbar.id, "longPress")
        return hub


_default_hub: MockHub | None = None


def default_mock_hub() -> MockHub:
    global _default_hub
    if _default_hub is None:
        _default_hub = MockHub.demo()
    return _default_hub


def reset_mock_hub() -> None:
    global _default_hub
    _default_hub = None
