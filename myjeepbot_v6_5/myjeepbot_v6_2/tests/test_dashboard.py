import unittest

from navigation import create_app
from navigation.gps import Receiver
from tests.test_gps import NOW, RIDGE_WALK, gga


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.gps = Receiver(clock=lambda: NOW)
        self.client = create_app(self.gps).test_client()

    def test_position_uses_the_onboard_receiver_and_never_the_browser(self):
        self.assertIsNone(self.client.get("/api/nav/position").get_json()["coordinates"])
        self.gps.feed(gga())
        response = self.client.get("/api/nav/position?lat=0&lon=0")
        self.assertEqual(response.get_json()["coordinates"][0], -117.2375)
        self.assertEqual(response.get_json()["source"], "live")
        self.assertTrue(response.cache_control.no_store)
        self.assertEqual(
            self.client.post("/set_mode", json={"mode": "full_drive"}).status_code, 404
        )

    def test_offline_map_and_search_catalog(self):
        response = self.client.get("/api/nav/catalog")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        names = {stop["name"] for stop in data["stops"]}
        self.assertTrue({"Geisel Library", "Price Center", "Library Walk", "Ridge Walk"} <= names)
        self.assertTrue(data["revision"])
        self.assertTrue(data["layers"]["buildings"])
        self.assertTrue(data["layers"]["paths"])

    def test_route_from_ridge_walk_to_geisel_stays_on_real_mapped_paths(self):
        self.gps.feed(RIDGE_WALK)
        data = self.client.get("/api/nav/catalog").get_json()
        goal = next(s for s in data["stops"] if s["name"] == "Geisel Library")
        response = self.client.post(
            "/api/nav/preview", json={"stop_id": goal["id"], "revision": data["revision"]}
        )
        self.assertEqual(response.status_code, 200)
        route = response.get_json()
        self.assertEqual(route["status"], "preview")
        self.assertEqual(route["source"], "live")
        self.assertEqual(route["geometry"]["type"], "LineString")
        coords = route["geometry"]["coordinates"]
        self.assertAlmostEqual(coords[0][0], -117.240735, places=5)
        self.assertEqual(coords[-1], data["nodes"][str(goal["node"])])
        self.assertTrue(350 < route["distance_m"] < 2000)
        self.assertGreater(len(coords), 10)
        self.assertTrue(route["crossings"])
        self.assertTrue(route["preview_only"])

    def test_preview_refuses_untrusted_start_or_stale_state(self):
        url = "/api/nav/preview"
        request = {"stop_id": "159385495"}
        self.assertEqual(
            self.client.post(url, json=request).get_json()["status"], "position_unavailable"
        )
        self.gps.feed(gga())
        for extras in [{"start": [0, 0]}, {"stop_id": "unknown"}, {"pin": [0, 1]}, {"stop_id": []}]:
            self.assertEqual(self.client.post(url, json=request | extras).status_code, 400)
        response = self.client.post(url, json=request | {"revision": "old"})
        self.assertEqual(response.get_json()["status"], "stale_data")
        self.assertNotIn("geometry", response.get_json())

    def test_pin_preview_uses_partial_path_and_rejects_distant_points(self):
        self.gps.feed(gga(lat="3252.698", lon="11714.2527"))

        def plan(pin):
            return self.client.post("/api/nav/preview", json={"pin": pin}).get_json()

        route = plan([-117.2375465, 32.8784])
        self.assertEqual(route["status"], "preview")
        self.assertAlmostEqual(route["distance_m"], 11.1, places=1)
        self.assertEqual(plan([-117.237545, 32.8783])["status"], "already_there")
        self.assertEqual(plan([-117.1, 32.7])["status"], "off_network")
        self.assertEqual(plan([False, 32.878])["status"], "invalid_destination")

    def test_crossings_can_be_excluded(self):
        self.gps.feed(RIDGE_WALK)
        result = self.client.post(
            "/api/nav/preview", json={"stop_id": "159385495", "avoid_crossings": True}
        )
        self.assertEqual(result.get_json()["status"], "no_route")
        self.assertNotIn("geometry", result.get_json())

    def test_leaving_a_crossing_junction_on_a_path_does_not_use_the_crossing(self):
        self.gps.feed(gga(lat="3252.616442", lon="11714.25180"))
        route = self.client.post(
            "/api/nav/preview",
            json={
                "pin": [-117.2375134, 32.8768521],
                "avoid_crossings": True,
            },
        ).get_json()
        self.assertEqual(route["status"], "preview")
        self.assertEqual(route["crossings"], [])
        self.assertAlmostEqual(route["distance_m"], 9.95, delta=0.1)
        self.assertEqual(len(route["geometry"]["coordinates"]), 2)

    def test_ambiguous_start(self):
        self.gps.feed(gga(lat="3252.60020946", lon="11714.17712055"))
        result = self.client.post("/api/nav/preview", json={"stop_id": "159385495"})
        self.assertEqual(result.get_json()["status"], "ambiguous_start")

    def test_disconnected_dashboard_only_shows_sample_data_by_explicit_choice(self):
        offline = create_app().test_client()
        self.assertFalse(offline.get("/api/nav/position").get_json()["ready"])
        sample = offline.get("/api/nav/position?demo=1").get_json()
        self.assertEqual(sample["source"], "sample")
        route = offline.post("/api/nav/preview?demo=1", json={"stop_id": "159385495"}).get_json()
        self.assertEqual(route["status"], "preview")
        self.assertEqual(route["source"], "sample")
        self.assertEqual(self.client.get("/api/nav/position?demo=1").get_json()["source"], "live")

    def test_controller_reserves_configured_and_runtime_motor_ports(self):
        import os
        import queue
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        config = SimpleNamespace(
            DEFAULT_DRIVE_MODE="manual",
            DEFAULT_STEERING_PORT="COM4",
            DEFAULT_DRIVE_PORT="COM7",
            NAV_GPS_PROTOCOL="nmea",
            NAV_GPS_BAUD=115200,
        )
        with (
            patch.dict("sys.modules", {"camera": MagicMock()}),
            patch("navigation.gps.listen") as listen,
        ):
            from web_server import JeepBotWebServer

            for port in ("COM4", "com7" if os.name == "nt" else "COM7", "COM8", "COM9"):
                with self.subTest(port=port), self.assertLogs("web_server", level="WARNING"):
                    config.NAV_GPS_PORT = port
                    server = JeepBotWebServer(config, queue.Queue(), motor_ports=("COM8", "COM9"))
                    listen.assert_not_called()
                    self.assertEqual(server.app.test_client().get("/plan").status_code, 404)

    def test_flask_controller_mount_does_not_change_drive_mode(self):
        import queue
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        with patch.dict("sys.modules", {"camera": MagicMock()}):
            from web_server import JeepBotWebServer

            server = JeepBotWebServer(SimpleNamespace(DEFAULT_DRIVE_MODE="manual"), queue.Queue())
        client = server.app.test_client()
        self.assertIn(b'href="/plan"', client.get("/").data)
        self.assertEqual(client.get("/plan").status_code, 200)
        response = client.post("/api/nav/preview?demo=1", json={"stop_id": "159385495"})
        self.assertEqual(response.get_json()["status"], "preview")
        self.assertEqual(client.get("/get_mode").get_json()["mode"], "manual")
