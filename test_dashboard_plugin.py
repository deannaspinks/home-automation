"""Read-only IkeaLights Dashboard page against a mock Actor replica."""

from __future__ import annotations

import unittest

from dashboard_plugin import IkeaLightsFrame, IkeaLightsPage, plugins
from ikea_actor import PROTOCOL, create_actor
from mocks import MockHub, MockLight


def demo_cache() -> dict:
    actor = create_actor(hub=MockHub.demo())
    return dict(actor.share)


class PluginRegistryTest(unittest.TestCase):
    def test_page_is_registered_under_the_protocol_name(self) -> None:
        short = PROTOCOL.rsplit("/", 1)[-1].split(":")[0]
        self.assertEqual(short, "ikea_lights")
        self.assertEqual(list(plugins), ["ikea_lights"])
        self.assertIs(plugins["ikea_lights"], IkeaLightsFrame)


class IkeaLightsPageTest(unittest.TestCase):
    def test_empty_cache_waits_for_share(self) -> None:
        rows = IkeaLightsPage().rows({})
        self.assertEqual(rows, [("waiting", "for this Service's shared state")])

    def test_house_rows_from_actor_replica(self) -> None:
        cache = demo_cache()
        rows = dict(IkeaLightsPage().rows(cache))
        self.assertIn("  KAJPLATS", rows)
        self.assertIn("off", rows["  KAJPLATS"])
        self.assertIn("  Meeting room", rows)
        self.assertIn("  Workshop", rows)
        self.assertIn("on", rows["  Workshop"])
        self.assertIn("  Studio", rows)
        self.assertIn("battery 87%", rows["  STYRBAR"])
        self.assertIn("battery 50%", rows["  BILRESA"])
        self.assertEqual(rows["listening"], "no")
        self.assertEqual(rows["last error"], "-")

    def test_command_updates_the_lamp_row(self) -> None:
        hub = MockHub(lights=[MockLight(device_id="1", name="KAJPLATS", is_on=False)])
        actor = create_actor(hub=hub)
        actor.on("KAJPLATS")
        rows = dict(IkeaLightsPage().rows(dict(actor.share)))
        self.assertIn("on", rows["  KAJPLATS"])
        self.assertIn("80%", rows["  KAJPLATS"])

    def test_help_is_the_only_page_key(self) -> None:
        page = IkeaLightsPage()
        self.assertEqual(page.action(ord("H")), ("help",))
        for reserved in "D?xX":
            self.assertIsNone(page.action(ord(reserved)))
        self.assertIsNone(page.action(ord("o")))
        self.assertIsNone(page.action(ord("t")))

    def test_unreachable_lamp_and_last_event(self) -> None:
        cache = {
            "lights": {
                "1": {
                    "id": "1",
                    "name": "Hall",
                    "kind": "light",
                    "reachable": False,
                    "on": True,
                    "brightness": 40,
                    "kelvin": 2700,
                },
            },
            "remotes": {},
            "listening": True,
            "event": {"name": "STYRBAR", "click": "singlePress"},
            "last_error": "-",
        }
        rows = dict(IkeaLightsPage().rows(cache))
        self.assertIn("unreachable", rows["  Hall"])
        self.assertEqual(rows["listening"], "yes")
        self.assertEqual(rows["last event"], "STYRBAR singlePress")
        self.assertEqual(rows["  (none)"], "")


if __name__ == "__main__":
    unittest.main()
