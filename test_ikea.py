"""Lights and remotes against in-memory mocks — no hub required."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from control import UnsupportedError, control
from discover import AmbiguousDeviceError, DeviceNotFoundError, discover, find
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
        self.assertEqual(names, ["KAJPLATS", "STYRBAR", "BILRESA"])
        light = rows[0]
        self.assertEqual(light["kind"], "light")
        self.assertFalse(light["on"])
        self.assertEqual(light["hue"], 60.0)
        styrbar = rows[1]
        self.assertEqual(styrbar["kind"], "remote")
        self.assertEqual(styrbar["battery"], 87)

    def test_discover_kind_filter(self) -> None:
        lights = discover(kind="light", hub=demo_hub())
        remotes = discover(kind="remote", hub=demo_hub())
        self.assertEqual([row["name"] for row in lights], ["KAJPLATS"])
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


class StatusListenMockTest(unittest.TestCase):
    def test_status_reads_current_light_and_remote(self) -> None:
        hub = demo_hub()
        light = status(name="KAJPLATS", hub=hub)
        self.assertEqual(light["kind"], "light")
        remote = status(name="STYRBAR", hub=hub)
        self.assertEqual(remote["battery"], 87)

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


if __name__ == "__main__":
    unittest.main()
