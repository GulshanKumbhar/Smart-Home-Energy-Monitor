"""Crawl the whole app from '/' and prove every link, form target and API call is connected."""
import os, re, sys, tempfile, unittest
from html import unescape
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app
from helpers import logged_in_client


class Connectivity(unittest.TestCase):
    def setUp(self):
        self.app, self.c = logged_in_client()
        self.c.post("/seed")

    def crawl(self):
        seen, queue, broken = set(), ["/"], []
        while queue:
            url = queue.pop()
            if url in seen:
                continue
            seen.add(url)
            r = self.c.get(url)
            if r.status_code != 200:
                broken.append((url, r.status_code))
                continue
            if "text/html" not in r.content_type:
                continue
            html = r.data.decode()
            for href in re.findall(r'href="(/[^"#]*)"', html):
                href = unescape(href)
                if not href.startswith("/static/"):
                    queue.append(href)
        return seen, broken

    def test_every_link_resolves(self):
        seen, broken = self.crawl()
        self.assertEqual(broken, [])
        for must in ("/", "/add", "/records", "/reports", "/calculator", "/tariff", "/export.csv"):
            self.assertIn(must, seen)
        self.assertTrue(any(u.startswith("/edit/") for u in seen))
        self.assertTrue(any(u.startswith("/reports?a=") for u in seen), "compare links missing")

    def test_form_targets_exist(self):
        rules = {r.rule for r in self.app.url_map.iter_rules()}
        for page in ("/", "/records", "/tariff", "/add", "/edit/1"):
            html = self.c.get(page).data.decode()
            for action in re.findall(r'<form[^>]*action="([^"]+)"', html):
                path = re.sub(r"/\d+", "/<int:rec_id>", action)
                self.assertIn(path, rules, f"{page} -> {action}")

    def test_full_user_journey(self):
        c = self.c
        # add -> lands on dashboard showing the new bill
        r = c.post("/add", data={"month": "2030-01", "entry_mode": "METER",
                                 "prev_reading": "50000", "curr_reading": "50900"}, follow_redirects=True)
        self.assertIn(b"900", r.data)
        self.assertIn(b"HIGH", r.data)                       # alert reaches dashboard
        self.assertIn(b"Compare with last month", r.data)    # dashboard -> reports link
        self.assertIn(b"Review entry", r.data)               # alert -> edit link
        # tariff edit propagates to dashboard, records, API and CSV
        c.post("/tariff", data={"upper": [""], "rate": ["1"], "fixed_charge": "0",
                                "duty_percent": "0", "threshold_percent": "25", "action": "save"})
        self.assertEqual(c.get("/api/chart-data").get_json()["bills"][-1], 900.0)
        self.assertIn(b"900.0", c.get("/export.csv").data)
        self.assertIn(b"900.00", c.get("/").data)
        # prev-reading API chains months together
        self.assertEqual(c.get("/api/prev-reading?month=2030-02").get_json()["prev_reading"], 50900.0)
        # calculator link uses latest month
        self.assertIn(b"units=900", c.get("/calculator").data)


if __name__ == "__main__":
    unittest.main()


class ThemeSwitcher(unittest.TestCase):
    def test_all_themes_wired(self):
        _, c = logged_in_client()
        for page in ("/", "/add", "/records", "/reports", "/tariff", "/calculator"):
            html = c.get(page).data.decode()
            for t in ("volt", "lagoon", "forest", "midnight"):
                self.assertIn(f'data-theme-pick="{t}"', html, page)
            self.assertIn("js/theme.js", html)
        css = c.get("/static/css/style.css").data.decode()
        for t in ("lagoon", "forest", "midnight"):
            self.assertIn(f'[data-theme="{t}"]', css)
        self.assertEqual(c.get("/static/js/theme.js").status_code, 200)
        # the sign-in page has the switcher too
        anon = create_app(os.path.join(tempfile.mkdtemp(), "a.db")).test_client()
        self.assertIn('data-theme-pick="midnight"', anon.get("/login").data.decode())
