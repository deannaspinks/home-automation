"""IKEA PipelineElements — command Frames become hub actions."""

from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any

import aiko_services as aiko
from control import UnsupportedError, control
from discover import AmbiguousDeviceError, DeviceNotFoundError, HubError, discover
from status import status as read_status

_OPTIONAL = frozenset({None, "nil", ""})
PIPELINE_DEFINITION = (
    Path(__file__).resolve().parent / "pipelines" / "ikea_lights_pipeline.json"
)


def _optional(value: Any) -> Any:
    if value in _OPTIONAL:
        return None
    return value


def _number(value: Any, converter: type) -> Any:
    optional = _optional(value)
    if optional is None:
        return None
    return converter(optional)


def _empty_device() -> dict[str, Any]:
    return {
        "action": None,
        "name": None,
        "id": None,
        "kind": None,
        "reachable": None,
        "on": None,
        "brightness": None,
        "hue": None,
        "saturation": None,
        "kelvin": None,
        "device_count": 0,
    }


class IkeaLight(aiko.PipelineElement):
    """Apply one hub command from Frame swag fields (P8, P10)."""

    def __init__(self, context: Any) -> None:
        context.set_protocol("ikea_light:0")
        context.call_init(self, "PipelineElement", context)

    def process_frame(self, stream: Any) -> tuple[aiko.StreamEvent, dict]:
        variables = self.get_variables(stream)
        action = _optional(variables.get("action"))
        if action is None:
            return aiko.StreamEvent.ERROR, {
                "diagnostic": "Frame needs action "
                "(on, off, toggle, colour, dim, white, discover, status)",
            }

        name = _optional(variables.get("name"))
        device_id = _optional(variables.get("device_id"))
        try:
            if action == "discover":
                kind = _optional(variables.get("kind"))
                rows = discover(kind=kind)
                out = _empty_device()
                out["action"] = action
                out["device_count"] = len(rows)
                if rows:
                    out.update(_device_fields(rows[0]))
                self.logger.info(
                    f"{self.my_id()} discover: {len(rows)} device(s)",
                )
                return aiko.StreamEvent.OKAY, out

            if action == "status":
                row = read_status(name=name, device_id=device_id)
                out = _device_output(action, row)
                self.logger.info(f"{self.my_id()} status: {row.get('name')}")
                return aiko.StreamEvent.OKAY, out

            options: dict[str, Any] = {}
            for key, converter in (
                ("hue", float),
                ("saturation", float),
                ("brightness", int),
                ("kelvin", int),
            ):
                value = _number(variables.get(key), converter)
                if value is not None:
                    options[key] = value
            row = control(
                action,
                name=name,
                device_id=device_id,
                **options,
            )
            out = _device_output(action, row)
            self.logger.info(f"{self.my_id()} {action}: {row.get('name')}")
            return aiko.StreamEvent.OKAY, out
        except (
            AmbiguousDeviceError,
            DeviceNotFoundError,
            HubError,
            UnsupportedError,
            ValueError,
        ) as exc:
            return aiko.StreamEvent.ERROR, {"diagnostic": str(exc)}


def run_lights_pipeline(
    frame_data: str,
    *,
    mqtt: bool = False,
    definition_path: Path | None = None,
) -> dict[str, Any]:
    """Run one Frame through (IkeaLight Inspect) and return the Frame swag."""
    path = definition_path or PIPELINE_DEFINITION
    pathname = str(path)
    definition = aiko.PipelineImpl.parse_pipeline_definition(pathname)
    responses: Queue = Queue()
    result: list[dict[str, Any]] = []

    def _finish_after_response() -> None:
        try:
            _stream_info, frame_out = responses.get(timeout=30)
        except Empty:
            frame_out = {}
        result.append(frame_out if isinstance(frame_out, dict) else {})
        aiko.process.terminate()

    waiter = Thread(target=_finish_after_response, daemon=True)
    waiter.start()
    pipeline = aiko.PipelineImpl.create_pipeline(
        pathname,
        definition,
        name=None,
        graph_path=None,
        stream_id=None,
        parameters={},
        frame_id=0,
        frame_data=frame_data,
        grace_time=60,
        queue_response=responses,
    )
    try:
        pipeline.run(mqtt_connection_required=mqtt)
    except SystemExit:
        pass
    waiter.join(timeout=5)
    return result[0] if result else {}


def _device_fields(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": row.get("name"),
        "id": row.get("id"),
        "kind": row.get("kind"),
        "reachable": row.get("reachable"),
        "on": row.get("on"),
        "brightness": row.get("brightness"),
        "hue": row.get("hue"),
        "saturation": row.get("saturation"),
        "kelvin": row.get("kelvin"),
    }


def _device_output(action: str, row: dict[str, Any]) -> dict[str, Any]:
    out = _empty_device()
    out["action"] = action
    out["device_count"] = 1
    out.update(_device_fields(row))
    return out
