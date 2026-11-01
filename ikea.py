#!/usr/bin/env python3
"""CLI: parse args and call discover / control / status."""

from __future__ import annotations

import functools
from typing import Any, Callable

import click

from control import DEFAULT_HUE, UnsupportedError, control
from discover import AmbiguousDeviceError, DeviceNotFoundError, HubError, discover
from status import listen, status

ClickCommand = Callable[..., Any]

_ACTOR_HELP = (
    "Send the command to the running ikea_lights Actor "
    "(needs mosquitto, Registrar, and ikea.py start)"
)


def print_row(row: dict[str, Any]) -> None:
    reachable = "reachable" if row["reachable"] else "unreachable"
    extra = ""
    if row["kind"] == "light":
        power = "on" if row.get("on") else "off"
        extra = (
            f"  {power}  brightness={row.get('brightness')}  "
            f"hue={row.get('hue')}  sat={row.get('saturation')}"
        )
    elif row["kind"] == "remote":
        extra = f"  battery={row.get('battery')}"
        if "on" in row:
            extra += f"  {'on' if row['on'] else 'off'}"
    click.echo(f"  {row['name']}\n    id={row['id']}  {row['kind']}{extra}  {reachable}")


def print_devices(rows: list[dict[str, Any]], kind: str | None = None) -> None:
    if not rows:
        if kind == "light":
            click.echo("No lights on the hub.")
        elif kind == "remote":
            click.echo("No remotes on the hub.")
        else:
            click.echo("No lights or remotes on the hub.")
        return
    for row in rows:
        print_row(row)


def print_status(row: dict[str, Any]) -> None:
    lines = [
        f"name:       {row['name']}",
        f"id:         {row['id']}",
        f"kind:       {row['kind']}",
        f"reachable:  {row['reachable']}",
    ]
    if "on" in row:
        lines.append(f"on:         {row['on']}")
    if row["kind"] == "light":
        lines.extend(
            [
                f"brightness: {row.get('brightness')}",
                f"hue:        {row.get('hue')}",
                f"saturation: {row.get('saturation')}",
                f"kelvin:     {row.get('kelvin')}",
            ],
        )
    elif row["kind"] == "remote":
        lines.append(f"battery:    {row.get('battery')}")
    click.echo("\n".join(lines))


def target_label(*, name: str | None, device_id: str | None) -> str:
    if name:
        return name
    if device_id:
        return device_id
    return "default target"


def target_options(func: ClickCommand) -> ClickCommand:
    func = click.option("--id", "device_id", help="DIRIGERA device id")(func)
    func = click.option(
        "--name",
        help="Device name as shown in the IKEA Home smart app",
    )(func)
    return func


def actor_option(func: ClickCommand) -> ClickCommand:
    return click.option("--actor", is_flag=True, help=_ACTOR_HELP)(func)


def hub_command(func: ClickCommand) -> ClickCommand:
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except AmbiguousDeviceError as exc:
            click.echo(f"{exc}. Pick one with --name or --id:\n", err=True)
            print_devices(discover())
            raise SystemExit(1) from exc
        except (HubError, DeviceNotFoundError, UnsupportedError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc

    return wrapper


def warn_if_unreachable(*, name: str | None, device_id: str | None) -> None:
    row = status(name=name, device_id=device_id)
    if not row["reachable"]:
        click.echo(f"Warning: {row['name']} is reported unreachable.", err=True)


def sent_to_actor(action: str, *, name: str | None = None, device_id: str | None = None) -> None:
    label = target_label(name=name, device_id=device_id)
    click.echo(f"{action}: sent to ikea_lights ({label})")


@click.group(
    help="Discover, control, and read IKEA lights and remotes through a DIRIGERA hub.",
    epilog=(
        "Lights: on, off, toggle, colour, dim, white. "
        "Remotes: listen. Either: discover, status. "
        "Actor: start. Use --actor to send a command to a running Actor."
    ),
)
def cli() -> None:
    pass


@cli.command("start", help="Run the IKEA lights Actor until Ctrl+C")
@hub_command
def start_cmd() -> None:
    from ikea_actor import start

    start()


@cli.command("discover", help="Discover lights and remotes")
@click.option("--kind", type=click.Choice(["light", "remote"]), help="Limit to lights or remotes")
@actor_option
@hub_command
def discover_cmd(kind: str | None, actor: bool) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.discover(kind))
        click.echo("Discover: sent to ikea_lights (see devices on the Dashboard)")
        return
    print_devices(discover(kind=kind), kind=kind)


@cli.command(help="Light: turn on (default yellow, 80%)")
@target_options
@click.option("--hue", type=float, help=f"Hue 0–360 (default {DEFAULT_HUE:g})")
@click.option("--saturation", type=float, help="Saturation 0.0–1.0")
@click.option("--brightness", type=int, help="Brightness 1–100")
@actor_option
@hub_command
def on(
    name: str | None,
    device_id: str | None,
    hue: float | None,
    saturation: float | None,
    brightness: int | None,
    actor: bool,
) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(
            lambda lights: lights.on(name, device_id, hue, saturation, brightness),
        )
        sent_to_actor("On", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    row = control(
        "on",
        hue=hue,
        saturation=saturation,
        brightness=brightness,
        name=name,
        device_id=device_id,
    )
    click.echo(f"On: {row['name']}")


@cli.command(help="Light: turn off")
@target_options
@actor_option
@hub_command
def off(name: str | None, device_id: str | None, actor: bool) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.off(name, device_id))
        sent_to_actor("Off", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("off", name=name, device_id=device_id)
    click.echo(f"Off: {row['name']}")


@cli.command(help="Light: toggle on/off (keeps colour)")
@target_options
@actor_option
@hub_command
def toggle(name: str | None, device_id: str | None, actor: bool) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.toggle(name, device_id))
        sent_to_actor("Toggle", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("toggle", name=name, device_id=device_id)
    click.echo(f"Toggle: {row['name']} is {'on' if row['on'] else 'off'}")


@cli.command(help="Light: set RGB colour (turns the lamp on)")
@target_options
@click.option("--hue", type=float, help=f"Hue 0–360 (default {DEFAULT_HUE:g})")
@click.option("--saturation", type=float, help="Saturation 0.0–1.0")
@actor_option
@hub_command
def colour(
    name: str | None,
    device_id: str | None,
    hue: float | None,
    saturation: float | None,
    actor: bool,
) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.colour(hue, saturation, name, device_id))
        sent_to_actor("Colour", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("colour", hue=hue, saturation=saturation, name=name, device_id=device_id)
    click.echo(f"Colour: hue={row.get('hue')} sat={row.get('saturation')}")


@cli.command(help="Light: set brightness 1–100 (turns the lamp on)")
@target_options
@click.argument("brightness", type=int)
@actor_option
@hub_command
def dim(brightness: int, name: str | None, device_id: str | None, actor: bool) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.dim(brightness, name, device_id))
        sent_to_actor("Dim", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    control("dim", brightness=brightness, name=name, device_id=device_id)
    click.echo(f"Brightness: {brightness}%")


@cli.command(help="Light: set white colour temperature (turns the lamp on)")
@target_options
@click.option(
    "--kelvin",
    type=int,
    default=4000,
    show_default=True,
    help="Colour temperature in kelvin",
)
@click.option("--brightness", type=int, help="Brightness 1–100")
@actor_option
@hub_command
def white(
    name: str | None,
    device_id: str | None,
    kelvin: int,
    brightness: int | None,
    actor: bool,
) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.white(kelvin, brightness, name, device_id))
        sent_to_actor("White", name=name, device_id=device_id)
        return
    warn_if_unreachable(name=name, device_id=device_id)
    control("white", kelvin=kelvin, brightness=brightness, name=name, device_id=device_id)
    click.echo(f"White: {kelvin} K")


@cli.command("status", help="Print current state of a light or remote")
@target_options
@actor_option
@hub_command
def status_cmd(name: str | None, device_id: str | None, actor: bool) -> None:
    if actor:
        from ikea_actor import run_command

        run_command(lambda lights: lights.refresh(name, device_id))
        click.echo(
            f"Refresh: sent to ikea_lights "
            f"({target_label(name=name, device_id=device_id)}; "
            f"see device on the Dashboard)",
        )
        return
    warn_if_unreachable(name=name, device_id=device_id)
    print_status(status(name=name, device_id=device_id))


@cli.command("listen", help="Remote: print button events until Ctrl+C")
@target_options
@click.option(
    "--raw",
    is_flag=True,
    help="Print every hub websocket message (dials often send none)",
)
@click.option(
    "--stop",
    is_flag=True,
    help="With --actor: stop Actor listen instead of starting it",
)
@actor_option
@hub_command
def listen_cmd(
    name: str | None,
    device_id: str | None,
    raw: bool,
    stop: bool,
    actor: bool,
) -> None:
    if actor:
        from ikea_actor import run_command

        if stop:
            run_command(lambda lights: lights.stop_listen())
            click.echo("Stop listen: sent to ikea_lights")
            return
        run_command(lambda lights: lights.listen(name, device_id, raw or None))
        sent_to_actor("Listen", name=name, device_id=device_id)
        click.echo("See event / listening on the Dashboard", err=True)
        return
    if stop:
        raise SystemExit("--stop only applies with --actor")
    click.echo("Listening for remote events. Ctrl+C to stop.", err=True)
    listen(raw=raw, name=name, device_id=device_id)


@cli.command(
    "pipeline",
    help='One-shot (IkeaLight Inspect) Frame, e.g. -fd "(action: on name: KAJPLATS)"',
)
@click.option(
    "--frame",
    "-fd",
    "frame_data",
    required=True,
    help='Frame data, e.g. "(action: on name: KAJPLATS)"',
)
@click.option(
    "--mqtt",
    is_flag=True,
    help="Require MQTT (Dashboard); default is local one-shot exit",
)
def pipeline_cmd(frame_data: str, mqtt: bool) -> None:
    from ikea_elements import run_lights_pipeline

    try:
        out = run_lights_pipeline(frame_data, mqtt=mqtt)
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(str(exc)) from exc
    if "diagnostic" in out and out.get("action") is None:
        raise SystemExit(out["diagnostic"])
    if out.get("action") == "discover":
        click.echo(f"Discover: {out.get('device_count', 0)} device(s)")
        return
    if out.get("name"):
        print_row(
            {
                "name": out.get("name"),
                "id": out.get("id"),
                "kind": out.get("kind"),
                "reachable": out.get("reachable"),
                "on": out.get("on"),
                "brightness": out.get("brightness"),
                "hue": out.get("hue"),
                "saturation": out.get("saturation"),
                "kelvin": out.get("kelvin"),
                "battery": None,
            },
        )
        return
    click.echo(str(out))


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
