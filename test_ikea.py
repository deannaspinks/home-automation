"""Lights and remotes against in-memory mocks — no hub required."""

from __future__ import annotations

import io
import time
import unittest
from contextlib import redirect_stdout
from typing import Any
from unittest.mock import patch

from control import UnsupportedError, control
from discover import (
    AmbiguousDeviceError,
    DeviceNotFoundError,
    HubError,
    connect,
    discover,
    find,
)
from ikea_actor import (
    ACTOR_NAME,
    IkeaLights,
    create_actor,
    run_command,
    service_filter,
)
from interfaces import Hub, Light, Remote
from mocks import MockHub, MockLight, MockRemote, default_mock_hub, reset_mock_hub
from status import listen, parse_hub_message, status


def demo_hub() -> MockHub:
    return MockHub.demo()


class MockContractsTest(unittest.TestCase):
    def test_demo_types_fulfil_interfaces(self) -> None:
        hub = demo_hub()
        self.assertIsInstance(hub, Hub)
        self.assertIsInstance(hub.get_lights()[0], Light)
        for remote in hub.get_controllers():
            self.assertIsInstance(remote, Remote)


class DiscoverMockTest(unittest.TestCase):
    def test_discover_lists_light_and_remotes(self) -> None:
        rows = discover(hub=demo_hub())
        names = [row["name"] for row in rows]
        self.assertEqual(
            names,
            ["KAJPLATS", "Meeting room", "Workshop", "Studio", "STYRBAR", "BILRESA"],
        )
        light = rows[0]
        self.assertEqual(light["kind"], "light")
        self.assertFalse(light["on"])
        self.assertEqual(light["hue"], 60.0)
        styrbar = rows[4]
        self.assertEqual(styrbar["kind"], "remote")
        self.assertEqual(styrbar["battery"], 87)

    def test_discover_kind_filter(self) -> None:
        lights = discover(kind="light", hub=demo_hub())
        remotes = discover(kind="remote", hub=demo_hub())
        self.assertEqual(
            [row["name"] for row in lights],
            ["KAJPLATS", "Meeting room", "Workshop", "Studio"],
        )
        self.assertEqual([row["name"] for row in remotes], ["STYRBAR", "BILRESA"])

    def test_find_by_name_and_id(self) -> None:
        hub = demo_hub()
        device, kind = find(hub, name="kajplats")
        self.assertEqual(kind, "light")
        self.assertEqual(device.attributes.custom_name, "KAJPLATS")
        device, kind = find(hub, device_id="remote-styrbar")
        self.assertEqual(kind, "remote")

    def test_find_without_target_is_ambiguous(self) -> None:
        with self.assertRaises(AmbiguousDeviceError) as caught:
            find(demo_hub())
        self.assertIn("KAJPLATS", caught.exception.names)

    def test_find_unknown_name(self) -> None:
        with self.assertRaises(DeviceNotFoundError):
            find(demo_hub(), name="NOPE")

    def test_demo_room_lamps_have_independent_defaults(self) -> None:
        hub = demo_hub()
        lights = {row["name"]: row for row in discover(kind="light", hub=hub)}
        kajplats = lights["KAJPLATS"]
        self.assertEqual(kajplats["id"], "light-kajplats")
        self.assertFalse(kajplats["on"])
        self.assertEqual(kajplats["brightness"], 80)
        self.assertEqual(kajplats["kelvin"], 4000)
        meeting = lights["Meeting room"]
        self.assertEqual(meeting["id"], "light-meeting")
        self.assertFalse(meeting["on"])
        self.assertEqual(meeting["brightness"], 80)
        self.assertEqual(meeting["kelvin"], 4000)
        workshop = lights["Workshop"]
        self.assertEqual(workshop["id"], "light-workshop")
        self.assertTrue(workshop["on"])
        self.assertEqual(workshop["brightness"], 18)
        self.assertEqual(workshop["kelvin"], 4000)
        studio = lights["Studio"]
        self.assertEqual(studio["id"], "light-studio")
        self.assertTrue(studio["on"])
        self.assertEqual(studio["brightness"], 80)
        self.assertEqual(studio["kelvin"], 2700)

    def test_find_empty_hub(self) -> None:
        with self.assertRaises(DeviceNotFoundError):
            find(MockHub())


class ControlMockTest(unittest.TestCase):
    def test_on_sets_default_yellow_and_brightness(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="KAJPLATS", is_on=False)])
        row = control("on", name="KAJPLATS", hub=hub)
        self.assertTrue(row["on"])
        self.assertEqual(row["hue"], 60.0)
        self.assertEqual(row["saturation"], 1.0)
        self.assertEqual(row["brightness"], 80)

    def test_off_toggle_colour_dim_white(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP", is_on=True)])
        self.assertFalse(control("off", name="LAMP", hub=hub)["on"])
        self.assertTrue(control("toggle", name="LAMP", hub=hub)["on"])
        row = control("colour", hue=200, saturation=0.5, name="LAMP", hub=hub)
        self.assertEqual(row["hue"], 200)
        self.assertEqual(row["saturation"], 0.5)
        self.assertEqual(control("dim", brightness=40, name="LAMP", hub=hub)["brightness"], 40)
        self.assertEqual(control("white", kelvin=2700, name="LAMP", hub=hub)["kelvin"], 2700)

    def test_remote_cannot_be_controlled(self) -> None:
        hub = demo_hub()
        with self.assertRaises(UnsupportedError):
            control("on", name="STYRBAR", hub=hub)

    def test_dim_requires_brightness(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP")])
        with self.assertRaises(UnsupportedError):
            control("dim", name="LAMP", hub=hub)

    def test_brightness_out_of_range(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP")])
        with self.assertRaises(ValueError):
            control("dim", brightness=0, name="LAMP", hub=hub)

    def test_demo_lamps_are_independently_controllable(self) -> None:
        hub = demo_hub()
        before = {row["name"]: row for row in discover(kind="light", hub=hub)}
        control("on", name="Meeting room", hub=hub)
        control("dim", brightness=40, name="Workshop", hub=hub)
        after = {row["name"]: row for row in discover(kind="light", hub=hub)}
        self.assertTrue(after["Meeting room"]["on"])
        self.assertEqual(after["Workshop"]["brightness"], 40)
        for name in ("KAJPLATS", "Studio"):
            self.assertEqual(after[name]["on"], before[name]["on"])
            self.assertEqual(after[name]["brightness"], before[name]["brightness"])
            self.assertEqual(after[name]["kelvin"], before[name]["kelvin"])
        self.assertFalse(after["KAJPLATS"]["on"])
        self.assertTrue(after["Studio"]["on"])
        self.assertEqual(
            after["Meeting room"]["brightness"],
            before["Meeting room"]["brightness"],
        )
        self.assertEqual(after["Workshop"]["on"], before["Workshop"]["on"])


class StatusListenMockTest(unittest.TestCase):
    def test_status_reads_current_light_and_remote(self) -> None:
        hub = demo_hub()
        light = status(name="KAJPLATS", hub=hub)
        self.assertEqual(light["kind"], "light")
        studio = status(name="Studio", hub=hub)
        self.assertTrue(studio["on"])
        self.assertEqual(studio["kelvin"], 2700)
        remote = status(name="STYRBAR", hub=hub)
        self.assertEqual(remote["battery"], 87)

    def test_demo_listen_prints_canned_styrbar_presses(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            listen(hub=demo_hub())
        out = buf.getvalue()
        self.assertIn("STYRBAR", out)
        self.assertIn("singlePress", out)
        self.assertIn("doublePress", out)
        self.assertIn("longPress", out)

    def test_listen_prints_queued_presses(self) -> None:
        hub = MockHub(remotes=[MockRemote(device_id="remote-styrbar", name="STYRBAR")])
        hub.press("remote-styrbar", "singlePress")
        hub.press("remote-styrbar", "doublePress")
        buf = io.StringIO()
        with redirect_stdout(buf):
            listen(hub=hub)
        out = buf.getvalue()
        self.assertIn("STYRBAR", out)
        self.assertIn("singlePress", out)
        self.assertIn("doublePress", out)

    def test_listen_filters_by_name(self) -> None:
        styrbar = MockRemote(device_id="remote-styrbar", name="STYRBAR")
        bilresa = MockRemote(device_id="remote-bilresa", name="BILRESA")
        hub = MockHub(remotes=[styrbar, bilresa])
        hub.press("remote-styrbar", "longPress")
        hub.press("remote-bilresa", "singlePress")
        buf = io.StringIO()
        with redirect_stdout(buf):
            listen(name="STYRBAR", hub=hub)
        out = buf.getvalue()
        self.assertIn("STYRBAR", out)
        self.assertIn("longPress", out)
        self.assertNotIn("BILRESA", out)

    def test_listen_without_remotes(self) -> None:
        with self.assertRaises(DeviceNotFoundError):
            listen(hub=MockHub(lights=[MockLight(device_id="1", name="LAMP")]))

    def test_listen_rejects_a_light(self) -> None:
        with self.assertRaises(DeviceNotFoundError):
            listen(name="KAJPLATS", hub=demo_hub())

    def test_parse_hub_message_remote_press(self) -> None:
        names = {"remote-styrbar": "STYRBAR"}
        payload = (
            '{"type":"remotePressEvent",'
            '"data":{"id":"remote-styrbar_1","clickPattern":"singlePress"}}'
        )
        event = parse_hub_message(payload, names)
        self.assertEqual(event["name"], "STYRBAR")
        self.assertEqual(event["type"], "remotePressEvent")
        self.assertEqual(event["click"], "singlePress")


class ConnectMockTest(unittest.TestCase):
    def tearDown(self) -> None:
        reset_mock_hub()

    def test_ikea_mock_connects_without_hub_credentials(self) -> None:
        reset_mock_hub()
        with patch.dict("os.environ", {"IKEA_MOCK": "1"}, clear=False):
            rows = discover()
        self.assertEqual(default_mock_hub().get_lights()[0].attributes.custom_name, "KAJPLATS")
        self.assertTrue(any(row["name"] == "KAJPLATS" for row in rows))


class ActorMockTest(unittest.TestCase):
    def test_actor_fulfils_ikea_lights_interface(self) -> None:
        actor = create_actor(hub=demo_hub())
        self.assertIsInstance(actor, IkeaLights)

    def test_start_publishes_the_house(self) -> None:
        actor = create_actor(hub=demo_hub())
        names = [row["name"] for row in actor.share["devices"]]
        self.assertEqual(
            names,
            ["KAJPLATS", "Meeting room", "Workshop", "Studio", "STYRBAR", "BILRESA"],
        )
        self.assertEqual(
            set(actor.share["lights"]),
            {"light-kajplats", "light-meeting", "light-workshop", "light-studio"},
        )
        self.assertEqual(actor.share["lights"]["light-meeting"]["name"], "Meeting room")
        self.assertEqual(set(actor.share["remotes"]), {"remote-styrbar", "remote-bilresa"})
        self.assertEqual(actor.share["last_error"], "-")
        self.assertIsNone(actor.share["device"])

    def test_on_publishes_snapshot_to_share(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="KAJPLATS", is_on=False)])
        actor = create_actor(hub=hub)
        actor.on("KAJPLATS")
        row = actor.share["device"]
        self.assertTrue(row["on"])
        self.assertEqual(row["name"], "KAJPLATS")
        self.assertEqual(row["hue"], 60.0)
        self.assertEqual(row["brightness"], 80)
        self.assertTrue(actor.share["lights"]["1"]["on"])
        self.assertEqual(actor.share["lights"]["1"]["brightness"], 80)

    def test_off_toggle_colour_dim_white(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP", is_on=True)])
        actor = create_actor(hub=hub)
        actor.off("LAMP")
        self.assertFalse(actor.share["device"]["on"])
        actor.toggle("LAMP")
        self.assertTrue(actor.share["device"]["on"])
        actor.colour(200, 0.5, "LAMP")
        self.assertEqual(actor.share["device"]["hue"], 200)
        self.assertEqual(actor.share["device"]["saturation"], 0.5)
        actor.dim(40, "LAMP")
        self.assertEqual(actor.share["device"]["brightness"], 40)
        actor.white(2700, "nil", "LAMP")
        self.assertEqual(actor.share["device"]["kelvin"], 2700)

    def test_discover_publishes_device_list(self) -> None:
        actor = create_actor(hub=demo_hub())
        actor.discover()
        names = [row["name"] for row in actor.share["devices"]]
        self.assertEqual(
            names,
            ["KAJPLATS", "Meeting room", "Workshop", "Studio", "STYRBAR", "BILRESA"],
        )
        self.assertIn("light-kajplats", actor.share["lights"])
        self.assertIn("remote-styrbar", actor.share["remotes"])

    def test_discover_kind_filters_devices_and_keeps_the_house(self) -> None:
        actor = create_actor(hub=demo_hub())
        actor.discover("light")
        names = [row["name"] for row in actor.share["devices"]]
        self.assertEqual(names, ["KAJPLATS", "Meeting room", "Workshop", "Studio"])
        self.assertIn("remote-styrbar", actor.share["remotes"])
        self.assertIn("light-studio", actor.share["lights"])

    def test_refresh_publishes_current_state(self) -> None:
        actor = create_actor(hub=demo_hub())
        actor.refresh("KAJPLATS")
        self.assertEqual(actor.share["device"]["kind"], "light")
        self.assertFalse(actor.share["device"]["on"])

    def test_methods_return_none(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP")])
        actor = create_actor(hub=hub)
        self.assertIsNone(actor.on("LAMP"))
        self.assertIsNone(actor.discover("light"))
        self.assertIsNone(actor.refresh("LAMP"))
        remote_actor = create_actor(hub=demo_hub())
        self.assertIsNone(remote_actor.press(name="STYRBAR"))
        self.assertIsNone(remote_actor.dial(40, name="BILRESA"))

    def test_service_filter_matches_actor_name(self) -> None:
        filt = service_filter()
        self.assertEqual(filt.name, ACTOR_NAME)
        self.assertEqual(filt.protocol, "*")

    def test_run_command_discovers_by_name_and_invokes(self) -> None:
        calls: list[str] = []

        def handler(lights: IkeaLights) -> None:
            calls.append(lights.__class__.__name__)

        with (
            patch("ikea_actor.aiko.do_command") as do_command,
            patch("ikea_actor.aiko.process.run") as process_run,
        ):

            def capture(interface, filt, command_handler, terminate=False):
                self.assertIs(interface, IkeaLights)
                self.assertEqual(filt.name, ACTOR_NAME)
                self.assertTrue(terminate)
                command_handler(object())

            do_command.side_effect = capture
            run_command(handler)

        self.assertEqual(calls, ["object"])
        process_run.assert_called_once_with()

    def test_on_remote_event_publishes_to_share(self) -> None:
        actor = create_actor(hub=demo_hub())
        actor._on_remote_event(
            {
                "name": "STYRBAR",
                "type": "remotePressEvent",
                "click": "singlePress",
                "id": "remote-styrbar_1",
            },
        )
        self.assertEqual(actor.share["event"]["name"], "STYRBAR")
        self.assertEqual(actor.share["event"]["click"], "singlePress")

    def test_listen_worker_posts_events_to_share(self) -> None:
        hub = MockHub(remotes=[MockRemote(device_id="remote-styrbar", name="STYRBAR")])
        hub.press("remote-styrbar", "singlePress")
        hub.press("remote-styrbar", "doublePress")
        actor = create_actor(hub=hub)

        def deliver(_topic: Any, command: str, args: list[Any], **_kwargs: Any) -> None:
            getattr(actor, command)(*args)

        with patch.object(actor, "_post_message", side_effect=deliver):
            actor.listen("STYRBAR")
            for _ in range(50):
                if not actor.share["listening"] and actor.share["event"] is not None:
                    break
                time.sleep(0.02)

        self.assertFalse(actor.share["listening"])
        self.assertEqual(actor.share["event"]["name"], "STYRBAR")
        self.assertEqual(actor.share["event"]["click"], "doublePress")

    def test_listen_without_remotes_stays_idle(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="LAMP")])
        actor = create_actor(hub=hub)
        actor.listen()
        self.assertFalse(actor.share["listening"])
        self.assertIsNone(actor.share["event"])
        self.assertIn("listen:", actor.share["last_error"])

    def test_share_key_replaces_dots_in_device_ids(self) -> None:
        from ikea_actor import share_key

        self.assertEqual(share_key("hub.light.1"), "hub_light_1")


def _kajplats_state(hub: MockHub) -> tuple[Any, ...]:
    lamp = next(light for light in hub.get_lights() if light.attributes.custom_name == "KAJPLATS")
    attrs = lamp.attributes
    return (
        attrs.is_on,
        attrs.light_level,
        attrs.color_hue,
        attrs.color_saturation,
        attrs.color_temperature,
    )


class RecordingHub:
    """Stand-in for a real DIRIGERA hub. Records whether press or dial touched it."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_lights(self) -> list[Any]:
        self.calls.append("get_lights")
        return []

    def get_controllers(self) -> list[Any]:
        self.calls.append("get_controllers")
        return []

    def create_event_listener(self, *_args: Any, **_kwargs: Any) -> None:
        self.calls.append("create_event_listener")

    def stop_event_listener(self) -> None:
        self.calls.append("stop_event_listener")


class ActorMockRemoteCommandTest(unittest.TestCase):
    def test_mock_press_updates_event_and_leaves_kajplats(self) -> None:
        hub = demo_hub()
        actor = create_actor(hub=hub)
        before = _kajplats_state(hub)
        self.assertIsNone(actor.press(name="STYRBAR", click="singlePress"))
        event = actor.share["event"]
        self.assertEqual(event["name"], "STYRBAR")
        self.assertEqual(event["type"], "remotePressEvent")
        self.assertEqual(event["click"], "singlePress")
        self.assertEqual(event["id"], "remote-styrbar_1")
        self.assertNotIn("button", event)
        self.assertEqual(_kajplats_state(hub), before)
        self.assertIsNone(actor.share["device"])

    def test_mock_press_keeps_styrbar_button_off_the_event(self) -> None:
        hub = demo_hub()
        actor = create_actor(hub=hub)
        self.assertIsNone(
            actor.press(name="STYRBAR", click="singlePress", button="on"),
        )
        event = actor.share["event"]
        self.assertEqual(event["id"], "remote-styrbar_1")
        self.assertEqual(event["click"], "singlePress")
        self.assertNotIn("button", event)

    def test_listen_still_observes_mock_press(self) -> None:
        hub = MockHub(remotes=[MockRemote(device_id="remote-styrbar", name="STYRBAR")])
        actor = create_actor(hub=hub)
        actor.press(name="STYRBAR", click="doublePress")
        self.assertEqual(actor.share["event"]["click"], "doublePress")

        def deliver(_topic: Any, command: str, args: list[Any], **_kwargs: Any) -> None:
            getattr(actor, command)(*args)

        with patch.object(actor, "_post_message", side_effect=deliver):
            actor.listen("STYRBAR")
            for _ in range(50):
                if not actor.share["listening"] and actor.share["event"] is not None:
                    break
                time.sleep(0.02)

        self.assertEqual(actor.share["event"]["name"], "STYRBAR")
        self.assertEqual(actor.share["event"]["click"], "doublePress")

    def test_mock_dial_updates_event_and_leaves_kajplats(self) -> None:
        hub = demo_hub()
        actor = create_actor(hub=hub)
        before = _kajplats_state(hub)
        queued_before = list(hub._messages)
        self.assertIsNone(actor.dial(40, name="BILRESA"))
        event = actor.share["event"]
        self.assertEqual(
            event,
            {
                "name": "BILRESA",
                "type": "dialTurn",
                "id": "remote-bilresa",
                "click": "brightness 40",
            },
        )
        self.assertEqual(_kajplats_state(hub), before)
        self.assertEqual(hub._messages, queued_before)
        self.assertIsNone(actor.share["device"])

    def test_press_on_light_changes_nothing(self) -> None:
        hub = demo_hub()
        actor = create_actor(hub=hub)
        before = _kajplats_state(hub)
        actor.press(name="KAJPLATS", click="singlePress")
        self.assertIsNone(actor.share["event"])
        self.assertEqual(_kajplats_state(hub), before)

    def test_dial_on_styrbar_changes_nothing(self) -> None:
        hub = demo_hub()
        actor = create_actor(hub=hub)
        before = _kajplats_state(hub)
        actor.dial(40, name="STYRBAR")
        self.assertIsNone(actor.share["event"])
        self.assertEqual(_kajplats_state(hub), before)

    def test_press_and_dial_reject_real_hub(self) -> None:
        hub = RecordingHub()
        actor = create_actor(hub=hub)
        boot_calls = list(hub.calls)
        with patch.dict("os.environ", {"IKEA_MOCK": ""}, clear=False):
            self.assertIsNone(actor.press(name="STYRBAR", click="singlePress"))
            self.assertIsNone(actor.dial(40, name="BILRESA"))
        self.assertEqual(hub.calls, boot_calls)
        self.assertIsNone(actor.share["event"])
        self.assertIsNone(actor.share["device"])


class CliActorFlagTest(unittest.TestCase):
    def test_on_actor_flag_sends_run_command(self) -> None:
        from click.testing import CliRunner

        from ikea import cli

        with patch("ikea_actor.run_command") as run_command:
            result = CliRunner().invoke(
                cli,
                ["on", "--actor", "--name", "KAJPLATS"],
            )
        self.assertEqual(result.exit_code, 0, result.output)
        run_command.assert_called_once()
        self.assertIn("sent to ikea_lights", result.output)
        self.assertIn("KAJPLATS", result.output)

    def test_on_without_actor_flag_stays_local(self) -> None:
        from click.testing import CliRunner

        from ikea import cli

        with (
            patch("ikea.warn_if_unreachable"),
            patch(
                "ikea.control",
                return_value={"name": "KAJPLATS", "on": True},
            ) as control_mock,
            patch("ikea_actor.run_command") as run_command,
        ):
            result = CliRunner().invoke(cli, ["on", "--name", "KAJPLATS"])
        self.assertEqual(result.exit_code, 0, result.output)
        run_command.assert_not_called()
        control_mock.assert_called_once()
        self.assertIn("On: KAJPLATS", result.output)

    def test_listen_actor_flag_sends_run_command(self) -> None:
        from click.testing import CliRunner

        from ikea import cli

        with patch("ikea_actor.run_command") as run_command:
            result = CliRunner().invoke(
                cli,
                ["listen", "--actor", "--name", "STYRBAR"],
            )
        self.assertEqual(result.exit_code, 0, result.output)
        run_command.assert_called_once()
        self.assertIn("sent to ikea_lights", result.output)

    def test_listen_actor_stop_sends_stop_listen(self) -> None:
        from click.testing import CliRunner

        from ikea import cli

        with patch("ikea_actor.run_command") as run_command:
            result = CliRunner().invoke(cli, ["listen", "--actor", "--stop"])
        self.assertEqual(result.exit_code, 0, result.output)
        run_command.assert_called_once()
        self.assertIn("Stop listen", result.output)


def _live_hub() -> Any:
    try:
        hub = connect()
        hub.get_lights()
    except HubError as exc:
        raise unittest.SkipTest("no DIRIGERA credentials") from exc
    except Exception as exc:
        raise unittest.SkipTest(
            f"no DIRIGERA on the local network ({type(exc).__name__})",
        ) from exc
    return hub


class HubLiveTest(unittest.TestCase):
    """Real hub. Skipped when DIRIGERA is absent. Does not change lamp state."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.hub = _live_hub()
        cls.rows = discover(hub=cls.hub)
        if not cls.rows:
            raise unittest.SkipTest("DIRIGERA is reachable but has no devices")

    def test_discover_returns_named_devices(self) -> None:
        for row in self.rows:
            self.assertIn(row["kind"], ("light", "remote"))
            self.assertTrue(row["name"])
            self.assertTrue(row["id"])

    def test_status_matches_discover_row(self) -> None:
        row = self.rows[0]
        live = status(name=row["name"], hub=self.hub)
        self.assertEqual(live["id"], row["id"])
        self.assertEqual(live["kind"], row["kind"])

    def test_actor_discover_and_refresh(self) -> None:
        actor = create_actor(hub=self.hub)
        self.assertIsInstance(actor, IkeaLights)
        self.assertIsNone(actor.discover())
        names = [row["name"] for row in actor.share["devices"]]
        self.assertEqual(names, [row["name"] for row in self.rows])
        lights = [row for row in self.rows if row["kind"] == "light"]
        if not lights:
            self.skipTest("no lights on the hub")
        target = lights[0]
        self.assertIsNone(actor.refresh(target["name"]))
        self.assertEqual(actor.share["device"]["id"], target["id"])
        self.assertEqual(actor.share["device"]["kind"], "light")


class PipelineMockTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_mock_hub()

    def test_pipeline_on_turns_light_on(self) -> None:
        from ikea_elements import run_lights_pipeline

        with patch.dict("os.environ", {"IKEA_MOCK": "1"}, clear=False):
            out = run_lights_pipeline("(action: on name: KAJPLATS)")
        self.assertEqual(out.get("action"), "on")
        self.assertEqual(out.get("name"), "KAJPLATS")
        self.assertTrue(out.get("on"))
        self.assertTrue(default_mock_hub().get_lights()[0].attributes.is_on)

    def test_pipeline_discover_counts_devices(self) -> None:
        from ikea_elements import run_lights_pipeline

        with patch.dict("os.environ", {"IKEA_MOCK": "1"}, clear=False):
            out = run_lights_pipeline("(action: discover)")
        self.assertEqual(out.get("action"), "discover")
        self.assertEqual(out.get("device_count"), 6)

    def test_pipeline_cli_invokes_runner(self) -> None:
        from click.testing import CliRunner

        from ikea import cli

        with patch("ikea_elements.run_lights_pipeline") as run_pipeline:
            run_pipeline.return_value = {
                "action": "on",
                "name": "KAJPLATS",
                "id": "light-1",
                "kind": "light",
                "reachable": True,
                "on": True,
                "brightness": 80,
                "hue": 60.0,
                "saturation": 1.0,
                "kelvin": None,
                "device_count": 1,
            }
            result = CliRunner().invoke(
                cli,
                ["pipeline", "-fd", "(action: on name: KAJPLATS)"],
            )
        self.assertEqual(result.exit_code, 0, result.output)
        run_pipeline.assert_called_once_with(
            "(action: on name: KAJPLATS)",
            mqtt=False,
        )
        self.assertIn("KAJPLATS", result.output)


if __name__ == "__main__":
    unittest.main()
