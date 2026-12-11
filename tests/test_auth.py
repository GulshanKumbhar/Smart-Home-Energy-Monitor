import os
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta

from helpers import logged_in_client, make_app, register
import database as db


def token(client, url="/login"):
    return re.search(r'name="_csrf" value="([^"]+)"', client.get(url).data.decode()).group(1)


class AccessControl(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.c = self.app.test_client()

    def test_every_page_requires_login(self):
        for url in ("/", "/add", "/records", "/reports", "/tariff", "/calculator", "/edit/1",
                    "/export.csv"):
            r = self.c.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/login", r.headers["Location"], url)

    def test_next_is_preserved(self):
        r = self.c.get("/reports?a=2026-01&b=2026-02")
        self.assertIn("next=", r.headers["Location"])

    def test_api_returns_401(self):
        for url in ("/api/chart-data", "/api/prev-reading?month=2026-01"):
            self.assertEqual(self.c.get(url).status_code, 401, url)

    def test_post_routes_blocked_when_logged_out(self):
        for url in ("/seed", "/delete/1", "/add"):
            r = self.c.post(url, data={})
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login", r.headers["Location"])

    def test_public_pages_open(self):
        for url in ("/login", "/register", "/static/css/style.css", "/static/js/auth.js"):
            self.assertEqual(self.c.get(url).status_code, 200, url)

    def test_logout_is_post_only(self):
        _, c = logged_in_client()
        self.assertEqual(c.get("/logout").status_code, 405)
        r = c.post("/logout", follow_redirects=True)
        self.assertIn(b"signed out", r.data)
        self.assertEqual(c.get("/").status_code, 302)          # session really gone


class Registration(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.c = self.app.test_client()

    def post(self, **kw):
        d = {"name": "Alice Test", "username": "alice", "password": "Passw0rd!", "confirm": "Passw0rd!"}
        d.update(kw)
        return self.c.post("/register", data=d)

    def test_validation_messages(self):
        cases = [({"password": "short1", "confirm": "short1"}, b"at least 8"),
                 ({"password": "onlyletters", "confirm": "onlyletters"}, b"letter and one number"),
                 ({"password": "12345678", "confirm": "12345678"}, b"letter and one number"),
                 ({"confirm": "Different1"}, b"do not match"),
                 ({"username": "a b"}, b"Username must be"),
                 ({"username": "ab"}, b"Username must be"),
                 ({"name": " "}, b"Enter your name"),
                 ({"username": "Passw0rd1", "password": "passw0rd1", "confirm": "passw0rd1"}, b"same as your username")]
        for kw, msg in cases:
            r = self.post(**kw)
            self.assertEqual(r.status_code, 200, kw)
            self.assertIn(msg, r.data, kw)

    def test_success_logs_in_and_hashes_password(self):
        r = self.post()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/").status_code, 200)
        conn = sqlite3.connect(self.app.config["DB_PATH"])
        stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertNotIn("Passw0rd!", stored)
        self.assertTrue(stored.startswith("pbkdf2:"))

    def test_duplicate_username_case_insensitive(self):
        self.post()
        other = self.app.test_client()
        r = other.post("/register", data={"name": "X Y", "username": "ALICE", "password": "Passw0rd!", "confirm": "Passw0rd!"})
        self.assertIn(b"already taken", r.data)

    def test_new_user_gets_default_tariff(self):
        self.post()
        self.assertIn(b"4.71", self.c.get("/tariff").data)


class Login(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        register(self.app.test_client(), "alice")
        self.c = self.app.test_client()

    def login(self, pw="Passw0rd!", user="alice", **extra):
        return self.c.post("/login", data={"username": user, "password": pw, **extra})

    def test_good_login(self):
        r = self.login()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/").status_code, 200)

    def test_username_is_case_insensitive(self):
        self.assertEqual(self.login(user="ALICE").status_code, 302)

    def test_wrong_password_and_unknown_user_look_identical(self):
        a = self.login(pw="nope").data
        b = self.login(user="ghost").data
        self.assertIn(b"Incorrect username or password", a)
        self.assertIn(b"Incorrect username or password", b)

    def test_next_redirect_and_open_redirect_blocked(self):
        r = self.login(next="/records")
        self.assertTrue(r.headers["Location"].endswith("/records"))
        for evil in ("//evil.com", "http://evil.com", "https://evil.com/x", "/\\evil.com", "javascript:alert(1)"):
            self.setUp()
            r = self.login(next=evil)
            self.assertEqual(r.status_code, 302, evil)
            self.assertNotIn("evil", r.headers["Location"], evil)

    def test_lockout_after_five_failures_then_expires(self):
        for _ in range(4):
            self.assertEqual(self.login(pw="bad").status_code, 200)
        r = self.login(pw="bad")
        self.assertEqual(r.status_code, 429)
        self.assertIn(b"locked", r.data)
        # correct password is refused while locked
        r = self.login()
        self.assertIn(b"Too many wrong attempts", r.data)
        self.assertEqual(self.c.get("/").status_code, 302)
        # lock expires -> normal login works and failures reset
        conn = sqlite3.connect(self.app.config["DB_PATH"])
        past = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
        conn.execute("UPDATE users SET locked_until=?", (past,)); conn.commit()
        self.assertEqual(self.login().status_code, 302)

    def test_success_resets_failure_counter(self):
        for _ in range(3):
            self.login(pw="bad")
        self.login()
        self.c.post("/logout")
        for _ in range(4):
            self.assertEqual(self.login(pw="bad").status_code, 200)   # would be locked if not reset

    def test_logged_in_user_skips_login_page(self):
        self.login()
        self.assertEqual(self.c.get("/login").status_code, 302)


class DataIsolation(unittest.TestCase):
    def test_users_cannot_see_or_change_each_others_data(self):
        app = make_app()
        a, b = app.test_client(), app.test_client()
        register(a, "alice"); register(b, "bob")
        a.post("/add", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "111"})
        self.assertIn(b"111", a.get("/records").data)
        self.assertNotIn(b"111", b.get("/records").data)
        # bob can add the same month independently
        b.post("/add", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "222"})
        self.assertIn(b"222", b.get("/records").data)
        self.assertNotIn(b"222", a.get("/records").data)
        # bob cannot open, edit or delete alice's record (id 1)
        self.assertIn(b"not found", b.get("/edit/1", follow_redirects=True).data.lower())
        b.post("/edit/1", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "999"})
        b.post("/delete/1")
        self.assertIn(b"111", a.get("/records").data)
        self.assertNotIn(b"999", a.get("/records").data)
        # tariffs are per user too
        a.post("/tariff", data={"upper": [""], "rate": ["1"], "fixed_charge": "0", "duty_percent": "0",
                                "threshold_percent": "25", "action": "save"})
        self.assertEqual(a.get("/api/chart-data").get_json()["bills"], [111.0])
        self.assertNotEqual(b.get("/api/chart-data").get_json()["bills"], [222.0])
        # CSV and API are scoped as well
        self.assertNotIn(b"111", b.get("/export.csv").data)


class Csrf(unittest.TestCase):
    def test_post_without_token_is_rejected(self):
        app = make_app(csrf=True)
        c = app.test_client()
        r = c.post("/register", data={"name": "Al", "username": "alice", "password": "Passw0rd!", "confirm": "Passw0rd!"},
                   follow_redirects=True)
        self.assertIn(b"session expired", r.data)
        conn = sqlite3.connect(app.config["DB_PATH"])
        try:
            n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        except sqlite3.OperationalError:      # rejected before the database was even created
            n = 0
        self.assertEqual(n, 0)

    def test_wrong_token_rejected_right_token_accepted(self):
        app = make_app(csrf=True)
        c = app.test_client()
        tok = token(c, "/register")
        bad = c.post("/register", data={"_csrf": "x" * 32, "name": "Al", "username": "alice",
                                        "password": "Passw0rd!", "confirm": "Passw0rd!"})
        self.assertEqual(bad.status_code, 302)
        self.assertIn("/login", bad.headers["Location"])
        tok = token(c, "/register")
        ok = c.post("/register", data={"_csrf": tok, "name": "Al", "username": "alice",
                                       "password": "Passw0rd!", "confirm": "Passw0rd!"})
        self.assertIn("/", ok.headers["Location"])
        # logged in: a forged delete/seed without token does nothing
        c.post("/seed", data={})
        self.assertEqual(c.get("/records").data.count(b'href="/edit/'), 0)       # forged request did nothing
        c.post("/seed", data={"_csrf": token(c, "/")})
        self.assertEqual(c.get("/records").data.count(b'href="/edit/'), 12)      # real request worked

    def test_every_post_form_carries_a_token(self):
        app = make_app(csrf=True)
        c = app.test_client()
        tok = token(c, "/register")
        c.post("/register", data={"_csrf": tok, "name": "Al", "username": "alice",
                                  "password": "Passw0rd!", "confirm": "Passw0rd!"})
        c.post("/seed", data={"_csrf": token(c, "/")})
        for url in ("/", "/records", "/add", "/edit/1", "/tariff"):
            html = c.get(url).data.decode()
            for form in re.findall(r'<form[^>]*method="post"[^>]*>.*?</form>', html, re.S):
                self.assertIn('name="_csrf"', form, url)


class LegacyMigration(unittest.TestCase):
    def test_old_single_user_data_goes_to_first_account(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        old = sqlite3.connect(path)
        old.executescript("""
            CREATE TABLE records (id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT NOT NULL UNIQUE,
              entry_mode TEXT NOT NULL, prev_reading REAL, curr_reading REAL, units REAL NOT NULL,
              notes TEXT DEFAULT '', created_at TEXT NOT NULL);
            CREATE TABLE tariff_slabs (id INTEGER PRIMARY KEY AUTOINCREMENT, slab_order INTEGER NOT NULL,
              lower_unit REAL NOT NULL, upper_unit REAL, rate REAL NOT NULL);
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO records(month, entry_mode, units, created_at) VALUES ('2026-01','DIRECT',321,'x');
            INSERT INTO tariff_slabs(slab_order, lower_unit, upper_unit, rate) VALUES (1,0,NULL,7.5);
            INSERT INTO settings VALUES ('fixed_charge','50'), ('duty_percent','0'), ('threshold_percent','25');
        """)
        old.commit(); old.close()
        app = make_app(path=path)
        first, second = app.test_client(), app.test_client()
        r = register(first, "alice")
        self.assertEqual(r.status_code, 302)
        page = first.get("/records").data
        self.assertIn(b"321", page)
        self.assertEqual(first.get("/api/chart-data").get_json()["bills"], [321 * 7.5 + 50])  # old tariff kept
        register(second, "bob")
        self.assertNotIn(b"321", second.get("/records").data)             # only the first user inherits


if __name__ == "__main__":
    unittest.main()
