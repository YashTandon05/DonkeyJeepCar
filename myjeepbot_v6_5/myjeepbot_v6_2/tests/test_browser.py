"""Optional browser tests use a Flask test client instead of a vehicle or server."""

import unittest
from urllib.parse import urlsplit

from navigation import create_app
from navigation.gps import Receiver
from tests.test_gps import NOW, RIDGE_WALK, gga

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Install Playwright and Chromium to exercise the dashboard")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = sync_playwright().start()
        cls.browser = cls.driver.chromium.launch()
        cls.addClassCleanup(cls.driver.stop)
        cls.addClassCleanup(cls.browser.close)

    def open_dashboard(self, receiver=None, width=1280, *, demo=False, height=820):
        client = create_app(receiver).test_client()
        self.requests = []
        self.errors = []
        page = self.browser.new_page(
            viewport={"width": width, "height": height},
            has_touch=width <= 570,
            is_mobile=width <= 570,
        )
        self.addCleanup(self.check_planner_requests)
        self.addCleanup(page.close)
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: self.errors.append(str(error)))

        def handle(route):
            req = route.request
            url = urlsplit(req.url)
            self.requests.append((req.method, url.netloc, url.path))
            response = client.open(
                url.path + "?" + url.query,
                method=req.method,
                data=req.post_data,
                content_type=req.headers.get("content-type"),
            )
            route.fulfill(
                status=response.status_code, body=response.data, content_type=response.content_type
            )
            response.close()

        page.route("**/*", handle)
        page.goto("http://jeep.test/plan" + ("?demo=1" if demo else ""))
        return page

    def test_fixed_start_is_explicit_and_never_controls_the_vehicle(self):
        page = self.open_dashboard(width=390, height=844)
        page.get_by_text("GPS offline", exact=True).wait_for()
        self.assertTrue(page.locator("header").get_by_text("JeepBot", exact=True).is_visible())
        self.assertIn(
            "Triton Autonomous Systems @ UC San Diego",
            page.locator("header").inner_text().replace("\n", " "),
        )
        self.assertFalse(page.locator("#drive").is_visible())
        page.get_by_role("link", name="Use Ridge Walk").click()
        page.get_by_text("631 m", exact=True).wait_for()
        page.get_by_text("1 road crossing", exact=True).wait_for()
        self.assertFalse(page.locator("#places").is_visible())
        self.assertFalse(page.get_by_label("Avoid road crossings").is_visible())
        start = page.get_by_role("button", name="Start autonomous drive")
        self.assertTrue(start.is_visible())
        self.assertTrue(start.is_disabled())
        page.evaluate("document.querySelector('#drive').click()")
        self.assertNotRegex(
            page.locator("body").inner_text().lower(),
            "preview|sample|demo|unverified|no drive commands|mapped crossing",
        )
        page.get_by_role("button", name="Change destination").tap()
        page.locator(".landmark b", has_text="Price Center").tap()
        page.get_by_text("573 m", exact=True).wait_for()
        page.get_by_text("4 road crossings", exact=True).wait_for()
        page.get_by_role("button", name="Clear route").click()
        self.assertTrue(page.get_by_role("combobox").is_visible())
        self.assertFalse(page.get_by_title("Selected destination").count())
        self.assertFalse(start.is_visible())

    def test_cancelled_search_keeps_route_and_exact_names_beat_categories(self):
        page = self.open_dashboard(demo=True)
        page.get_by_text("631 m", exact=True).wait_for()
        change = page.get_by_role("button", name="Change destination")
        search = page.get_by_role("combobox")
        change.click()
        search.press("Enter")
        page.get_by_text("631 m", exact=True).wait_for()
        change.click()
        search.fill("no-such-stop")
        page.get_by_text("No matching places", exact=False).wait_for()
        search.press("Escape")
        self.assertEqual(change.inner_text(), "Geisel Library")
        self.assertEqual(page.locator("#result").inner_text(), "631 m")
        self.assertEqual(self.requests.count(("POST", "jeep.test", "/api/nav/preview")), 1)
        change.click()
        search.fill("Student Center")
        search.press("Enter")
        self.assertEqual(change.inner_text(), "Student Center")
        page.get_by_text("228 m", exact=True).wait_for()
        self.assertTrue(change.evaluate("el => el === document.activeElement"))

    def test_offline_stop_survives_switching_to_fixed_start(self):
        page = self.open_dashboard()
        search = page.get_by_role("combobox")
        search.fill("RIMAC")
        search.press("ArrowDown")
        search.press("Enter")
        page.get_by_text("GPS unavailable", exact=True).wait_for()
        self.assertFalse(page.get_by_role("button", name="Replan").is_visible())
        page.get_by_role("link", name="Use Ridge Walk").click()
        page.get_by_text("1.12 km", exact=True).wait_for()
        self.assertEqual(page.locator("#change").inner_text(), "RIMAC Arena")

    def test_keyboard_pin_and_crossing_inspection(self):
        page = self.open_dashboard(demo=True)
        page.get_by_role("button", name="Dismiss pin tip").wait_for()
        page.get_by_role("button", name="1 road crossing").click()
        page.get_by_text("Road crossing 1 of 1", exact=True).wait_for()
        page.get_by_role("button", name="Show route or campus").click()
        campus = page.get_by_role("region", name="Campus path map")
        campus.focus()
        campus.press("ArrowRight")
        self.assertTrue(page.locator("#reticle").is_visible())
        campus.press("Enter")
        self.assertEqual(page.locator("#change").inner_text(), "Dropped pin")
        self.assertFalse(page.locator("#pin-tip").is_visible())
        self.assertFalse(page.locator("#reticle").is_visible())

    def test_pin_tip_dismissal_survives_map_focus_and_reload(self):
        page = self.open_dashboard(demo=True)
        page.get_by_text("631 m", exact=True).wait_for()
        tip = page.locator("aside #pin-tip")
        self.assertIn("Enter", tip.inner_text())
        page.get_by_role("button", name="Dismiss pin tip").click()
        self.assertFalse(tip.is_visible())
        page.locator("#map").focus()
        self.assertFalse(page.locator("#reticle").is_visible())
        page.reload()
        page.get_by_text("631 m", exact=True).wait_for()
        self.assertFalse(tip.is_visible())

    def test_touch_pin_clears_tip_without_focusing_search(self):
        page = self.open_dashboard(width=390, height=844, demo=True)
        page.get_by_text("631 m", exact=True).wait_for()
        tip = page.locator("aside #pin-tip")
        self.assertEqual(tip.inner_text(), "Tap the map to drop a pin.")
        page.locator("#map").tap(position={"x": 140, "y": 140})
        self.assertEqual(page.locator("#change").inner_text(), "Dropped pin")
        self.assertFalse(tip.is_visible())
        page.locator("#map").focus()
        self.assertFalse(tip.is_visible())

    def test_failed_map_load_can_be_retried(self):
        page = self.open_dashboard(demo=True)
        page.get_by_text("631 m", exact=True).wait_for()
        page.route("**/api/nav/catalog", lambda route: route.abort(), times=1)
        page.reload()
        page.get_by_text("Campus map unavailable", exact=False).wait_for()
        self.assertTrue(page.get_by_role("combobox").is_disabled())
        self.assertFalse(page.locator("#drive").is_visible())
        page.get_by_role("button", name="Reload map").click()
        page.get_by_text("631 m", exact=True).wait_for()

    def check_planner_requests(self):
        self.assertEqual(self.errors, [])
        self.assertIn(("POST", "jeep.test", "/api/nav/preview"), self.requests)
        for method, host, path in self.requests:
            self.assertEqual(host, "jeep.test")
            self.assertTrue(path.startswith(("/plan", "/api/nav/")))
            if method != "GET":
                self.assertEqual((method, path), ("POST", "/api/nav/preview"))

    def test_live_start_and_preview_follow_receiver_state(self):
        clock = [NOW]
        gps = Receiver(clock=lambda: clock[0], monotonic=lambda: clock[0])
        page = self.open_dashboard(gps)
        page.get_by_role("combobox").click()
        page.get_by_role("option", name="Geisel Library", exact=True).click()
        page.get_by_text("Waiting for GPS", exact=True).last.wait_for()
        page.get_by_title("Selected destination").wait_for()
        gps.feed(RIDGE_WALK)
        page.get_by_title("Jeep position").wait_for()
        page.get_by_role("button", name="Replan").click()
        page.get_by_text("631 m", exact=True).wait_for()
        self.assertTrue(page.get_by_role("button", name="Start autonomous drive").is_disabled())
        page.get_by_role("button", name="Route options").click()
        page.get_by_label("Avoid road crossings").check()
        page.get_by_text("No route found", exact=True).wait_for()
        page.get_by_role("button", name="Allow road crossings").click()
        page.get_by_text("631 m", exact=True).wait_for()
        gps.feed(gga(lat="3252.722972", lon="11714.44110"))
        page.get_by_text("Route cleared", exact=True).wait_for()
        page.get_by_role("button", name="Replan").click()
        page.get_by_text("Start is 3.8 m from path", exact=False).wait_for()
        clock[0] += 20
        page.get_by_text("Route cleared", exact=True).wait_for()
        self.assertEqual(page.get_by_title("Jeep position").count(), 0)
