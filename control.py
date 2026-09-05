"""Control a light. Targeting comes from discover.find."""

from __future__ import annotations

from typing import Any

from discover import connect, find, snapshot

DEFAULT_HUE = 60.0
DEFAULT_SATURATION = 1.0
DEFAULT_BRIGHTNESS = 80


class UnsupportedError(Exception):
    pass


def control(
    action: str,
    *,
    name: str | None = None,
    device_id: str | None = None,
    hub: Any | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    hub = hub or connect()
    device, kind = find(hub, name=name, device_id=device_id)
    if kind == "remote":
        raise UnsupportedError(
            "Remotes are inputs. Use listen to watch button presses.",
        )
    _control_light(device, action, kwargs)
    device = device.reload()
    return snapshot(device, kind)


def _control_light(lamp: Any, action: str, options: dict[str, Any]) -> None:
    try:
        handler = _LIGHT_HANDLERS[action]
    except KeyError:
        raise UnsupportedError(f"Unknown action {action!r}") from None
    handler(lamp, options)


def _handle_off(lamp: Any, _options: dict[str, Any]) -> None:
    lamp.set_light(False)


def _handle_toggle(lamp: Any, _options: dict[str, Any]) -> None:
    lamp.set_light(not lamp.reload().attributes.is_on)


def _handle_on(lamp: Any, options: dict[str, Any]) -> None:
    _ensure_on(lamp)
    _apply_colour(lamp, options)
    _set_level(lamp, _option(options, "brightness", DEFAULT_BRIGHTNESS))


def _handle_colour(lamp: Any, options: dict[str, Any]) -> None:
    _ensure_on(lamp)
    _apply_colour(lamp, options)


def _handle_dim(lamp: Any, options: dict[str, Any]) -> None:
    level = options.get("brightness")
    if level is None:
        raise UnsupportedError("dim requires brightness")
    _ensure_on(lamp)
    _set_level(lamp, level)


def _handle_white(lamp: Any, options: dict[str, Any]) -> None:
    kelvin = options.get("kelvin")
    if kelvin is None:
        raise UnsupportedError("white requires kelvin")
    _ensure_on(lamp)
    lamp.set_color_temperature(color_temp=kelvin)
    if options.get("brightness") is not None:
        _set_level(lamp, options["brightness"])


def _option(options: dict[str, Any], key: str, default: Any) -> Any:
    value = options.get(key)
    return default if value is None else value


def _ensure_on(lamp: Any) -> None:
    if not lamp.attributes.is_on:
        lamp.set_light(True)


def _apply_colour(lamp: Any, options: dict[str, Any]) -> None:
    lamp.set_light_color(
        hue=_option(options, "hue", DEFAULT_HUE),
        saturation=_option(options, "saturation", DEFAULT_SATURATION),
    )


def _set_level(lamp: Any, level: int) -> None:
    if not 1 <= level <= 100:
        raise ValueError("Brightness must be 1–100")
    lamp.set_light_level(light_level=level)


_LIGHT_HANDLERS = {
    "off": _handle_off,
    "toggle": _handle_toggle,
    "on": _handle_on,
    "colour": _handle_colour,
    "dim": _handle_dim,
    "white": _handle_white,
}
