import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analysis
import tariff
import validation
from app import create_app
from helpers import logged_in_client

SLABS = [(0, 100, 4.0), (100, 300, 8.0), (300, None, 12.0)]


class TariffTests(unittest.TestCase):
    def test_within_first_slab(self):
        self.assertEqual(tariff.estimate_bill(50, SLABS)["total"], 200.0)

    def test_across_slabs(self):
        # 100*4 + 150*8 = 1600
        self.assertEqual(tariff.estimate_bill(250, SLABS)["energy_charge"], 1600.0)

    def test_open_ended_slab(self):
        # 100*4 + 200*8 + 100*12 = 3200
        self.assertEqual(tariff.estimate_bill(400, SLABS)["energy_charge"], 3200.0)

    def test_boundary(self):
        self.assertEqual(tariff.estimate_bill(100, SLABS)["energy_charge"], 400.0)

    def test_fixed_and_duty(self):
        b = tariff.estimate_bill(100, SLABS, fixed_charge=100, duty_percent=10)
        self.assertEqual(b["duty"], 50.0)
        self.assertEqual(b["total"], 550.0)

    def test_zero_units_no_fixed_charge(self):
        self.assertEqual(tariff.estimate_bill(0, SLABS, 100, 10)["total"], 0.0)

    def test_validate_slabs(self):
        ok, err = tariff.validate_slabs(["100", "300", ""], ["4", "8", "12"])
        self.assertIsNone(err)
        self.assertEqual(ok, [(0, 100.0, 4.0), (100.0, 300.0, 8.0), (300.0, None, 12.0)])
        _, err = tariff.validate_slabs(["300", "100", ""], ["4", "8", "12"])
        self.assertIn("greater", err)
        _, err = tariff.validate_slabs(["100", ""], ["4", "-1"])
        self.assertIn("negative", err)

    def test_next_slab_info(self):
        info = tariff.next_slab_info(90, SLABS)
        self.assertEqual(info["remaining"], 10)
        self.assertEqual(info["next_rate"], 8.0)
        self.assertIsNone(tariff.next_slab_info(500, SLABS))


class ValidationTests(unittest.TestCase):
    def test_unit_delta(self):
        self.assertEqual(validation.calculate_units(1000, 1250.5), 250.5)

    def test_reverse_reading_rejected(self):
        with self.assertRaises(ValueError):
            validation.calculate_units(1000, 900)

    def test_negative_and_text(self):
        for bad in (-5, "abc", "", None, "nan"):
            with self.assertRaises(ValueError):
                validation.calculate_units(bad, 100)

    def test_bad_month(self):
        with self.assertRaises(ValueError):
            validation.validate_entry({"month": "2026-13", "entry_mode": "DIRECT", "units": "10"})

    def test_direct_entry(self):
        d = validation.validate_entry({"month": "2026-01", "entry_mode": "DIRECT", "units": "123.456"})
        self.assertEqual(d["units"], 123.46)


class AnalysisTests(unittest.TestCase):
    def _recs(self, units):
        return [{"month": f"2026-{i + 1:02d}", "units": u, "bill": u * 5} for i, u in enumerate(units)]

    def test_high_flag(self):
        out = analysis.analyse(self._recs([100, 100, 100, 200]), 25)
        self.assertEqual(out[-1]["status"], "HIGH")
        self.assertEqual(out[0]["status"], "NORMAL")

    def test_rising_and_drop(self):
        out = analysis.analyse(self._recs([100, 130]), 25)
        self.assertEqual(out[1]["status"], "RISING")
        out = analysis.analyse(self._recs([100, 60]), 25)
        self.assertEqual(out[1]["status"], "DROP")

    def test_normal(self):
        out = analysis.analyse(self._recs([100, 105, 98]), 25)
        self.assertTrue(all(r["status"] == "NORMAL" for r in out))

    def test_compare(self):
        r = analysis.compare_months({"units": 100, "bill": 500}, {"units": 150, "bill": 800})
        self.assertEqual(r["units_diff"], 50)
        self.assertEqual(r["units_pct"], 50.0)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.app, self.c = logged_in_client()

    def test_pages_load_empty(self):
        for url in ("/", "/add", "/records", "/reports", "/tariff", "/calculator", "/calculator?units=250",
                    "/api/chart-data", "/export.csv"):
            self.assertEqual(self.c.get(url).status_code, 200, url)

    def test_add_meter_then_duplicate(self):
        r = self.c.post("/add", data={"month": "2026-01", "entry_mode": "METER",
                                      "prev_reading": "1000", "curr_reading": "1180"}, follow_redirects=True)
        self.assertIn(b"180", r.data)
        r = self.c.post("/add", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "50"})
        self.assertIn(b"already exists", r.data)

    def test_reject_bad_reading(self):
        r = self.c.post("/add", data={"month": "2026-02", "entry_mode": "METER",
                                      "prev_reading": "500", "curr_reading": "400"})
        self.assertIn(b"cannot be less", r.data)

    def test_seed_and_views(self):
        self.c.post("/seed")
        for url in ("/", "/records", "/api/chart-data", "/export.csv"):
            self.assertEqual(self.c.get(url).status_code, 200, url)
        data = self.c.get("/api/chart-data").get_json()
        self.assertEqual(len(data["labels"]), 12)
        self.assertEqual(data["status"][-1], "HIGH")
        a, b = data["labels"][0], data["labels"][-1]
        recs = self.c.get("/records").data
        self.assertIn(b"HIGH", recs)
        months = [m for m in __import__("re").findall(rb'href="/edit/(\d+)"', recs)]
        self.assertEqual(len(months), 12)

    def test_edit_delete_compare(self):
        for m, u in (("2026-01", 100), ("2026-02", 160)):
            self.c.post("/add", data={"month": m, "entry_mode": "DIRECT", "units": u})
        r = self.c.get("/reports?a=2026-01&b=2026-02")
        self.assertIn(b"compareChart", r.data)
        self.assertIn(b"+60", r.data)
        self.c.post("/edit/1", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "120"})
        self.assertIn(b"120", self.c.get("/records").data)
        self.c.post("/delete/1")
        self.assertNotIn(b"/edit/1\"", self.c.get("/records").data)

    def test_tariff_update_changes_bill(self):
        self.c.post("/add", data={"month": "2026-01", "entry_mode": "DIRECT", "units": "100"})
        r = self.c.post("/tariff", data={"upper": ["", ], "rate": ["10"], "fixed_charge": "0",
                                         "duty_percent": "0", "threshold_percent": "25", "action": "save"},
                        follow_redirects=True)
        self.assertIn(b"Tariff saved", r.data)
        self.assertEqual(self.c.get("/api/chart-data").get_json()["bills"], [1000.0])

    def test_tariff_invalid(self):
        r = self.c.post("/tariff", data={"upper": ["300", "100", ""], "rate": ["1", "2", "3"],
                                         "fixed_charge": "0", "duty_percent": "0",
                                         "threshold_percent": "25", "action": "save"})
        self.assertIn(b"upper limit must be greater", r.data)


if __name__ == "__main__":
    unittest.main()
