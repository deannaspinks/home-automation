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


def target_options(func: ClickCommand) -> ClickCommand:
    func = click.option("--id", "device_id", help="DIRIGERA device id")(func)
    func = click.option(
        "--name",
        help="Device name as shown in the IKEA Home smart app",
    )(func)
    return func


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


@click.group(
    help="Discover, control, and read IKEA lights and remotes through a DIRIGERA hub.",
    epilog=(
        "Lights: on, off, toggle, colour, dim, white. "
        "Remotes: listen. Either: discover, status."
    ),
)
def cli() -> None:
    pass


@cli.command("discover", help="Discover lights and remotes")
@click.option("--kind", type=click.Choice(["light", "remote"]), help="Limit to lights or remotes")
@hub_command
def discover_cmd(kind: str | None) -> None:
    print_devices(discover(kind=kind), kind=kind)


@cli.command(help="Light: turn on (default yellow, 80%)")
@target_options
@click.option("--hue", type=float, help=f"Hue 0–360 (default {DEFAULT_HUE:g})")
@click.option("--saturation", type=float, help="Saturation 0.0–1.0")
@click.option("--brightness", type=int, help="Brightness 1–100")
@hub_command
def on(
    name: str | None,
    device_id: str | None,
    hue: float | None,
    saturation: float | None,
    brightness: int | None,
) -> None:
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
@hub_command
def off(name: str | None, device_id: str | None) -> None:
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("off", name=name, device_id=device_id)
    click.echo(f"Off: {row['name']}")


@cli.command(help="Light: toggle on/off (keeps colour)")
@target_options
@hub_command
def toggle(name: str | None, device_id: str | None) -> None:
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("toggle", name=name, device_id=device_id)
    click.echo(f"Toggle: {row['name']} is {'on' if row['on'] else 'off'}")


@cli.command(help="Light: set RGB colour (turns the lamp on)")
@target_options
@click.option("--hue", type=float, help=f"Hue 0–360 (default {DEFAULT_HUE:g})")
@click.option("--saturation", type=float, help="Saturation 0.0–1.0")
@hub_command
def colour(
    name: str | None,
    device_id: str | None,
    hue: float | None,
    saturation: float | None,
) -> None:
    warn_if_unreachable(name=name, device_id=device_id)
    row = control("colour", hue=hue, saturation=saturation, name=name, device_id=device_id)
    click.echo(f"Colour: hue={row.get('hue')} sat={row.get('saturation')}")


@cli.command(help="Light: set brightness 1–100 (turns the lamp on)")
@target_options
@click.argument("brightness", type=int)
@hub_command
def dim(brightness: int, name: str | None, device_id: str | None) -> None:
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
@hub_command
def white(name: str | None, device_id: str | None, kelvin: int, brightness: int | None) -> None:
    warn_if_unreachable(name=name, device_id=device_id)
    control("white", kelvin=kelvin, brightness=brightness, name=name, device_id=device_id)
    click.echo(f"White: {kelvin} K")


@cli.command("status", help="Print current state of a light or remote")
@target_options
@hub_command
def status_cmd(name: str | None, device_id: str | None) -> None:
    warn_if_unreachable(name=name, device_id=device_id)
    print_status(status(name=name, device_id=device_id))


@cli.command("listen", help="Remote: print button events until Ctrl+C")
@target_options
@click.option(
    "--raw",
    is_flag=True,
    help="Print every hub websocket message (dials often send none)",
)
@hub_command
def listen_cmd(name: str | None, device_id: str | None, raw: bool) -> None:
    click.echo("Listening for remote events. Ctrl+C to stop.", err=True)
    listen(raw=raw, name=name, device_id=device_id)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
