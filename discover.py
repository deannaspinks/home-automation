"""Discover lights and remotes on a DIRIGERA hub."""

from __future__ import annotations

import os
from typing import Any

import dirigera
from dotenv import load_dotenv


class HubError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass


class AmbiguousDeviceError(Exception):
    def __init__(self, names: list[str]) -> None:
        self.names = names
        joined = ", ".join(names) if names else "(unnamed)"
        super().__init__(f"Several devices found: {joined}")


def _use_mocks() -> bool:
    return (os.environ.get("IKEA_MOCK") or "").strip().lower() in {"1", "true", "yes"}


def connect() -> Any:
    load_dotenv()
    if _use_mocks():
        from mocks import default_mock_hub

        return default_mock_hub()
    ip = (os.environ.get("DIRIGERA_IP") or "").strip()
    token = (os.environ.get("DIRIGERA_TOKEN") or "").strip()
    if not ip or not token:
        raise HubError(
            "Set DIRIGERA_IP and DIRIGERA_TOKEN (see .env.example). "
            "Create a token with: generate-token <hub-ip>",
        )
    return dirigera.Hub(token=token, ip_address=ip)


def list_devices(hub: Any | None = None) -> list[tuple[Any, str]]:
    hub = hub or connect()
    items = [(lamp, "light") for lamp in hub.get_lights()]
    items.extend((remote, "remote") for remote in hub.get_controllers())
    return items


def snapshot(device: Any, kind: str) -> dict[str, Any]:
    attrs = device.attributes
    row: dict[str, Any] = {
        "id": device.id,
        "name": attrs.custom_name or device.id,
        "kind": kind,
        "reachable": bool(device.is_reachable),
        "model": getattr(attrs, "model", "") or "",
    }
    is_on = getattr(attrs, "is_on", None)
    if kind == "light":
        row["on"] = bool(is_on)
        row["brightness"] = attrs.light_level
        row["hue"] = attrs.color_hue
        row["saturation"] = attrs.color_saturation
        row["kelvin"] = attrs.color_temperature
    elif kind == "remote":
        row["battery"] = getattr(attrs, "battery_percentage", None)
        if is_on is not None:
            row["on"] = bool(is_on)
    return row


def find(
    hub: Any | None = None,
    *,
    name: str | None = None,
    device_id: str | None = None,
) -> tuple[Any, str]:
    hub = hub or connect()
    items = list_devices(hub)
    if not items:
        raise DeviceNotFoundError(
            "No lights or remotes on the hub. Pair a device in the IKEA Home smart app.",
        )

    if device_id:
        matches = [
            (device, kind) for device, kind in items if device.id == device_id
        ]
        if not matches:
            raise DeviceNotFoundError(f"No light or remote with id {device_id!r}")
        return matches[0]

    preferred = (name or "").strip()
    if preferred:
        matches = [
            (device, kind)
            for device, kind in items
            if (device.attributes.custom_name or device.id).lower()
            == preferred.lower()
        ]
        if not matches:
            available_names = ", ".join(
                device.attributes.custom_name or device.id for device, _ in items
            )
            raise DeviceNotFoundError(
                f"No light or remote named {preferred!r}. "
                f"Available: {available_names}",
            )
        return matches[0]

    if len(items) == 1:
        return items[0]
    raise AmbiguousDeviceError(
        [device.attributes.custom_name or device.id for device, _ in items],
    )


def discover(kind: str | None = None, hub: Any | None = None) -> list[dict[str, Any]]:
    rows = [
        snapshot(device, device_kind)
        for device, device_kind in list_devices(hub)
    ]
    if kind:
        rows = [row for row in rows if row["kind"] == kind]
    return rows
