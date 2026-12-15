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

    def open_dashboard(self, receiver=None, width=1280):
        client = create_app(receiver).test_client()
        self.requests = []
        self.errors = []
        page = self.browser.new_page(viewport={"width": width, "height": 820})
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
        page.goto("http://jeep.test/plan")
        return page

    def test_sample_navigation_is_explicit_and_never_controls_the_vehicle(self):
        page = self.open_dashboard(width=390)
        page.get_by_text("No receiver", exact=True).first.wait_for()
        page.get_by_role("link", name="Explore sample").click()
        page.get_by_text("Sample position", exact=True).first.wait_for()
        page.get_by_text("631 m", exact=True).wait_for()
        page.get_by_role("searchbox").fill("Price")
        page.get_by_role("button", name="Price Center", exact=True).first.click()
        page.get_by_text("573 m", exact=True).wait_for()
        page.get_by_role("button", name="Clear route").click()
        page.get_by_text("Choose a destination", exact=True).first.wait_for()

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
        page.get_by_role("button", name="Geisel Library", exact=True).click()
        page.get_by_text("Waiting for GPS", exact=True).last.wait_for()
        page.get_by_title("Selected destination").wait_for()
        gps.feed(RIDGE_WALK)
        page.get_by_title("Jeep position").wait_for()
        page.get_by_role("button", name="Replan").click()
        page.get_by_text("631 m", exact=True).wait_for()
        page.get_by_label("Avoid crossings").check()
        page.get_by_text("No preview", exact=True).wait_for()
        page.get_by_label("Avoid crossings").uncheck()
        page.get_by_text("631 m", exact=True).wait_for()
        gps.feed(gga(lat="3252.722972", lon="11714.44110"))
        page.get_by_text("Preview cleared", exact=True).wait_for()
        page.get_by_role("button", name="Replan").click()
        page.get_by_text("Start is 3.8 m from path", exact=False).wait_for()
        clock[0] += 20
        page.get_by_text("Preview cleared", exact=True).wait_for()
        self.assertEqual(page.get_by_title("Jeep position").count(), 0)
