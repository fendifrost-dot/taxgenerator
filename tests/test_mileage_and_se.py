"""Standard mileage, Schedule C Part IV, and Schedule SE omission."""
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from taxgenerator.__main__ import main
from taxgenerator.compute import compute_individual_return
from taxgenerator.config import validate_config
from taxgenerator.state_il import compute_il_original
from taxgenerator.stored_client import config_from_stored
from taxgenerator.vehicle import standard_mileage_amount


def _stored(year, miles, expenses=None):
    client = {
        "id": "client-1",
        "first_name": "Pat",
        "last_name": "Lee",
        "filing_status": "single",
        "street_address": "1 Main St",
        "city": "Example",
        "state": "IL",
        "zip": "60601",
    }
    tax_return = {
        "workflow_state": {
            "filer": {"filing_status": "single"},
            "vehicle_method": "standard_mileage",
            "business_miles": miles,
            "manual_income": [{"type": "business_income", "amount": 10000}],
            "entered_expenses": expenses or [
                {"category": "Car & Gas (Fuel)", "amount": 600, "treatment": "business_100pct", "business_use_percent": 100},
                {"category": "Vehicle Repairs, Oil & Tires", "amount": 480, "treatment": "business_100pct", "business_use_percent": 100},
                {"category": "Auto Insurance, Tolls & Parking", "amount": 420, "treatment": "business_100pct", "business_use_percent": 100},
                {"category": "Marketing & Advertising", "amount": 100, "treatment": "business"},
            ],
        }
    }
    return config_from_stored(client, tax_return, year)


class MileageAndSeTests(unittest.TestCase):
    def test_standard_mileage_rates_and_actual_costs_excluded(self):
        expected = {
            2023: (77241, 50593),
            2024: (79111, 53004),
            2025: (79869, 55908),
        }
        for year, (miles, amount) in expected.items():
            self.assertEqual(standard_mileage_amount(year, miles), amount)
            cfg = _stored(year, miles)
            sc = cfg["years"][year]["schedule_c"]
            self.assertEqual(sc["car_truck"], amount)
            self.assertEqual(sc["advertising"], 100)
            computed = compute_individual_return(cfg, year)
            self.assertEqual(computed["sch_c"]["expenses"]["L9_car_truck"], amount)

    def test_actual_method_keeps_vehicle_costs(self):
        client = {
            "id": "client-1",
            "first_name": "Pat",
            "last_name": "Lee",
            "filing_status": "single",
            "street_address": "1 Main St",
            "city": "Example",
            "state": "IL",
            "zip": "60601",
        }
        tax_return = {"workflow_state": {
            "filer": {"filing_status": "single"},
            "manual_income": [{"type": "business_income", "amount": 10000}],
            "entered_expenses": [
                {"category": "Car & Gas (Fuel)", "amount": 600, "treatment": "business_100pct", "business_use_percent": 100},
            ],
        }}
        cfg = config_from_stored(client, tax_return, 2024)
        self.assertEqual(cfg["years"][2024]["schedule_c"]["car_truck"], 600)

    def test_part_iv_mileage_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            base = {
                "client_id": "mileage_example",
                "filer": {
                    "first_name": "Pat",
                    "last_name": "Lee",
                    "ssn": "000-00-0000",
                    "filing_status": "single",
                },
                "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                "schedule_c": {"principal_business": ""},
                "years": {"2024": {"schedule_c": {
                    "gross_receipts": 80000,
                    "vehicle_method": "standard_mileage",
                    "business_miles": 1000,
                    "vehicle_no_personal_use": True,
                }}},
            }
            path.write_text(json.dumps(base))
            out = Path(tmp) / "out"
            self.assertEqual(main(["--client", str(path), "--year", "2024", "--out", str(out)]), 0)
            doc = pymupdf.open(next(out.glob("*_RETURN.pdf")))
            page = next(p for p in doc if "Information on Your Vehicle" in p.get_text())
            text = page.get_text()
            self.assertIn("1,000", text)
            self.assertNotIn("03/04/2020", text)
            words = page.get_text("words")
            no_marks = [w for w in words if w[4] == "X" and w[0] > 530 and 430 < w[1] < 450]
            self.assertTrue(no_marks)

            base["years"]["2024"]["schedule_c"]["vehicle_placed_in_service"] = "03/04/2020"
            base["years"]["2024"]["schedule_c"]["commuting_miles"] = 12
            base["years"]["2024"]["schedule_c"]["other_miles"] = 3
            path.write_text(json.dumps(base))
            self.assertEqual(main([
                "--client", str(path), "--year", "2024", "--out", str(out),
                "--filename", "dated.pdf",
            ]), 0)
            dated = pymupdf.open(out / "dated.pdf")
            dated_text = next(p.get_text() for p in dated if "Information on Your Vehicle" in p.get_text())
            self.assertIn("03", dated_text)
            self.assertIn("04", dated_text)
            self.assertIn("2020", dated_text)
            self.assertIn("12", dated_text)

    def test_schedule_se_omitted_on_loss_and_tax_is_zero(self):
        cfg = validate_config({
            "client_id": "loss_example",
            "filer": {
                "first_name": "Pat",
                "last_name": "Lee",
                "ssn": "000-00-0000",
                "filing_status": "single",
            },
            "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
            "schedule_c": {"principal_business": ""},
            "years": {"2024": {"schedule_c": {
                "gross_receipts": 1000,
                "advertising": 4000,
            }}},
        })
        federal = compute_individual_return(cfg, 2024)
        illinois = compute_il_original(cfg, 2024)
        self.assertLessEqual(federal["net_profit"], 0)
        self.assertEqual(federal["total_tax"], 0)
        self.assertEqual(illinois["total_tax"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            path.write_text(json.dumps({
                "client_id": "loss_example",
                "filer": {
                    "first_name": "Pat",
                    "last_name": "Lee",
                    "ssn": "000-00-0000",
                    "filing_status": "single",
                },
                "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                "schedule_c": {"principal_business": ""},
                "years": {"2024": {"schedule_c": {"gross_receipts": 1000, "advertising": 4000}}},
            }))
            out = Path(tmp) / "out"
            self.assertEqual(main(["--client", str(path), "--year", "2024", "--out", str(out)]), 0)
            doc = pymupdf.open(next(out.glob("*_RETURN.pdf")))
            titles = [page.get_text().splitlines()[0] for page in doc if page.get_text()]
            joined = "\n".join(titles)
            self.assertNotIn("Self-Employment Tax", joined)
            self.assertFalse(any("8959" in page.get_text()[:80] for page in doc))


if __name__ == "__main__":
    unittest.main()
