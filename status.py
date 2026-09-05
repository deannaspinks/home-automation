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


def listen(
    *,
    name: str | None = None,
    device_id: str | None = None,
    raw: bool = False,
    hub: Any | None = None,
) -> None:
    hub = hub or connect()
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

    names_by_id = {
        device.id: device.attributes.custom_name or device.id for device, _ in remotes
    }

    def on_message(_ws: Any, message: str) -> None:
        if raw:
            click.echo(message)
            return
        try:
            payload = json.loads(message)
        except json.JSONDecodeError:
            return
        data = payload.get("data") or {}
        event_id = str(data.get("id") or "")
        remote_name = _remote_name(event_id, names_by_id)
        if remote_name is None:
            return
        event_type = payload.get("type") or ""
        if event_type == "remotePressEvent":
            click_pattern = data.get("clickPattern", "")
            click.echo(
                f"{remote_name}  type={event_type}  "
                f"click={click_pattern}  id={event_id}",
            )
            return
        if event_type == "deviceStateChanged":
            attrs = data.get("attributes") or {}
            extra = "  ".join(f"{key}={value}" for key, value in attrs.items())
            line = f"{remote_name}  type={event_type}  id={event_id}"
            if extra:
                line = f"{line}  {extra}"
            click.echo(line)
            return
        click.echo(
            f"{remote_name}  type={event_type}  id={event_id}  {json.dumps(data)}",
        )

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
