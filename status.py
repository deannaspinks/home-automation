"""Read current state, or listen to remote button events."""

from __future__ import annotations

import json
from typing import Any

import click

from discover import DeviceNotFoundError, connect, find, list_devices, snapshot

_REMOTE_HINT = "Remotes are inputs. Use listen to watch button presses."


def status(
    *,
    name: str | None = None,
    device_id: str | None = None,
    hub: Any | None = None,
) -> dict[str, Any]:
    hub = hub or connect()
    device, kind = find(hub, name=name, device_id=device_id)
    device = device.reload()
    return snapshot(device, kind)


def select_remotes(
    hub: Any,
    *,
    name: str | None = None,
    device_id: str | None = None,
) -> list[tuple[Any, str]]:
    remotes = [
        (device, kind) for device, kind in list_devices(hub) if kind == "remote"
    ]
    if name or device_id:
        device, kind = find(hub, name=name, device_id=device_id)
        if kind != "remote":
            raise DeviceNotFoundError(_REMOTE_HINT)
        relation = getattr(device, "relation_id", None)
        if relation:
            remotes = [
                (other, other_kind)
                for other, other_kind in remotes
                if other.id == device.id
                or getattr(other, "relation_id", None) == relation
            ]
        else:
            remotes = [(device, kind)]
    if not remotes:
        raise DeviceNotFoundError(
            "No remotes on the hub. Pair a remote in the IKEA Home smart app.",
        )
    return remotes


def remote_names_by_id(remotes: list[tuple[Any, str]]) -> dict[str, str]:
    return {
        device.id: device.attributes.custom_name or device.id for device, _ in remotes
    }


def parse_hub_message(
    message: str,
    names_by_id: dict[str, str],
    *,
    raw: bool = False,
) -> dict[str, Any] | None:
    """Turn one hub websocket payload into an event dict, or None to ignore."""
    if raw:
        return {"raw": message}
    try:
        payload = json.loads(message)
    except json.JSONDecodeError:
        return None
    data = payload.get("data") or {}
    event_id = str(data.get("id") or "")
    remote_name = _remote_name(event_id, names_by_id)
    if remote_name is None:
        return None
    event_type = payload.get("type") or ""
    event: dict[str, Any] = {
        "name": remote_name,
        "type": event_type,
        "id": event_id,
    }
    # remotePressEvent + clickPattern; many remotes collapse onto {id}_1:
    # https://github.com/sanjoyg/dirigera_platform/issues/177
    if event_type == "remotePressEvent":
        event["click"] = data.get("clickPattern", "")
        return event
    if event_type == "deviceStateChanged":
        attrs = data.get("attributes") or {}
        if attrs:
            event["attributes"] = attrs
        return event
    event["data"] = data
    return event


def format_hub_event(event: dict[str, Any]) -> str:
    if "raw" in event:
        return str(event["raw"])
    remote_name = event.get("name", "")
    event_type = event.get("type", "")
    event_id = event.get("id", "")
    if event_type == "remotePressEvent":
        return (
            f"{remote_name}  type={event_type}  "
            f"click={event.get('click', '')}  id={event_id}"
        )
    if event_type == "deviceStateChanged":
        attrs = event.get("attributes") or {}
        extra = "  ".join(f"{key}={value}" for key, value in attrs.items())
        line = f"{remote_name}  type={event_type}  id={event_id}"
        if extra:
            line = f"{line}  {extra}"
        return line
    data = event.get("data")
    if data is not None:
        return f"{remote_name}  type={event_type}  id={event_id}  {json.dumps(data)}"
    return f"{remote_name}  type={event_type}  id={event_id}"


# A BILRESA dial does not emit websocket events:
# https://github.com/sanjoyg/dirigera_platform/issues/172
def listen(
    *,
    name: str | None = None,
    device_id: str | None = None,
    raw: bool = False,
    hub: Any | None = None,
) -> None:
    hub = hub or connect()
    remotes = select_remotes(hub, name=name, device_id=device_id)
    names_by_id = remote_names_by_id(remotes)

    def on_message(_ws: Any, message: str) -> None:
        event = parse_hub_message(message, names_by_id, raw=raw)
        if event is None:
            return
        click.echo(format_hub_event(event))

    def on_error(_ws: Any, error: Any) -> None:
        click.echo(error, err=True)

    try:
        hub.create_event_listener(on_message=on_message, on_error=on_error)
    except KeyboardInterrupt:
        hub.stop_event_listener()


def _remote_name(event_id: str, names_by_id: dict[str, str]) -> str | None:
    if event_id in names_by_id:
        return names_by_id[event_id]
    if "_" not in event_id:
        return None
    return names_by_id.get(event_id.rsplit("_", 1)[0])
