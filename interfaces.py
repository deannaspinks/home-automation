"""Roles for lights, remotes, and a hub. No behaviour — implementations fill these in."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable


class Device(ABC):
    """Something that can be discovered and snapshotted."""

    @property
    @abstractmethod
    def id(self) -> str:
        ...

    @property
    @abstractmethod
    def is_reachable(self) -> bool:
        ...

    @property
    @abstractmethod
    def attributes(self) -> Any:
        ...

    @abstractmethod
    def reload(self) -> Device:
        ...


class Light(Device):
    """A lamp that can be switched, coloured, dimmed, and set to white."""

    @abstractmethod
    def set_light(self, lamp_on: bool) -> None:
        ...

    @abstractmethod
    def set_light_level(self, light_level: int) -> None:
        ...

    @abstractmethod
    def set_light_color(self, hue: float, saturation: float) -> None:
        ...

    @abstractmethod
    def set_color_temperature(self, color_temp: int) -> None:
        ...


class Remote(Device):
    """An input controller. Presses arrive as hub events, not as commands."""

    @property
    @abstractmethod
    def relation_id(self) -> str | None:
        ...


OnMessage = Callable[[Any, str], None]
OnError = Callable[[Any, Any], None]


class Hub(ABC):
    """Lists lights and remotes, and delivers remote button events."""

    @abstractmethod
    def get_lights(self) -> list[Light]:
        ...

    @abstractmethod
    def get_controllers(self) -> list[Remote]:
        ...

    @abstractmethod
    def create_event_listener(
        self,
        on_message: OnMessage | None = None,
        on_error: OnError | None = None,
        **kwargs: Any,
    ) -> None:
        ...

    @abstractmethod
    def stop_event_listener(self) -> None:
        ...
