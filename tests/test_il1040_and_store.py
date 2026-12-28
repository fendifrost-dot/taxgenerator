"""Original IL-1040 generation and stored-draft mapping."""
import json
import tempfile
import unittest
from pathlib import Path

from taxgenerator.__main__ import main
from taxgenerator.state_il import compute_il_original
from taxgenerator.stored_client import config_from_stored, apply_generation_ssn
from taxgenerator.config import ConfigError, identity_complete, validate_config


def _complete_cfg(year):
    return validate_config({
        "client_id": "synthetic_il",
        "filer": {
            "first_name": "Pat",
            "last_name": "Lee",
            "ssn": "000-00-0000",
            "filing_status": "single",
        },
        "address": {
            "street": "1 Main St",
            "city": "Example",
            "state": "IL",
            "zip": "60601",
        },
        "schedule_c": {"principal_business": "Consulting"},
        "years": {str(year): {"schedule_c": {
            "gross_receipts": 50000,
            "advertising": 1000,
            "meals_50pct": 500,
        }}},
    })


class IllinoisOriginalTests(unittest.TestCase):
    def test_exemption_amounts_are_year_specific(self):
        expected = {2023: 2425, 2024: 2775, 2025: 2850}
        for year, exemption in expected.items():
            model = compute_il_original(_complete_cfg(year), year)
            self.assertEqual(model["lines"]["10a"], exemption)
            self.assertGreater(model["federal_agi"], 0)
            self.assertEqual(model["amount_owed"], model["total_tax"])

    def test_cli_writes_il1040_for_each_year(self):
        for year in (2023, 2024, 2025):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "client.json"
                cfg = _complete_cfg(year)
                # validate_config converts year keys to int; write original JSON
                path.write_text(json.dumps({
                    "client_id": "synthetic_il",
                    "filer": {
                        "first_name": "Pat",
                        "last_name": "Lee",
                        "ssn": "000-00-0000",
                        "filing_status": "single",
                    },
                    "address": {
                        "street": "1 Main St",
                        "city": "Example",
                        "state": "IL",
                        "zip": "60601",
                    },
                    "schedule_c": {"principal_business": "Consulting"},
                    "years": {str(year): {"schedule_c": {"gross_receipts": 50000}}},
                }))
                out = Path(tmp) / "out"
                rc = main([
                    "--client", str(path),
                    "--year", str(year),
                    "--state", "IL",
                    "--out", str(out),
                ])
                self.assertEqual(rc, 0, year)
                written = list(out.glob(f"*_{year}_IL1040.pdf"))
                self.assertEqual(len(written), 1)
                self.assertGreater(written[0].stat().st_size, 1000)

    def test_stored_draft_maps_only_known_deductions(self):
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
                "manual_income": [{"type": "business_income", "amount": 10000}],
                "entered_expenses": [
                    {"category": "Marketing & Advertising", "amount": 700, "treatment": "business"},
                    {"category": "Business Meals (50% Rule)", "amount": 300, "treatment": "business_meals_50pct_rule"},
                    {"category": "Personal Food & Groceries", "amount": 900, "treatment": "personal_not_deductible"},
                    {"category": "Car & Gas (Fuel)", "amount": 400, "treatment": "mixed_unallocated"},
                    {"category": "Office Supplies & Equipment", "amount": 200, "treatment": "business_or_asset"},
                ],
            }
        }
        cfg = config_from_stored(client, tax_return, 2024)
        sc = cfg["years"][2024]["schedule_c"]
        self.assertEqual(sc["gross_receipts"], 10000)
        self.assertEqual(sc["advertising"], 700)
        self.assertEqual(sc["meals_50pct"], 150)
        self.assertNotIn("car_truck", sc)
        self.assertNotIn("supplies", sc)
        self.assertFalse(identity_complete(cfg))
        self.assertIn("Car & Gas (Fuel)", cfg["_unallocated_expenses"])
        self.assertIn("Office Supplies & Equipment", cfg["_unallocated_expenses"])

    def test_business_100pct_rows_use_stored_amounts(self):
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
                "manual_income": [{"type": "business_income", "amount": 10000}],
                "entered_expenses": [
                    {"category": "Home / Office Rent & Lease", "amount": 2400, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Utilities (Electric, Gas, Water)", "amount": 360, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Internet & Phone", "amount": 240, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Car & Gas (Fuel)", "amount": 600, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Vehicle Repairs, Oil & Tires", "amount": 480, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Auto Insurance, Tolls & Parking", "amount": 420, "treatment": "business_100pct", "business_use_percent": 100},
                    {"category": "Business Meals (50% Rule)", "amount": 300, "treatment": "business_meals_50pct_rule"},
                    {"category": "Personal Food & Groceries", "amount": 900, "treatment": "personal_not_deductible"},
                    {"category": "Office Supplies & Equipment", "amount": 200, "treatment": "business_or_asset"},
                    {"category": "Car & Gas (Fuel)", "amount": 50, "treatment": "business_100pct"},
                ],
            }
        }
        cfg = config_from_stored(client, tax_return, 2024)
        sc = cfg["years"][2024]["schedule_c"]
        self.assertEqual(sc["rent_other"], 2400)
        self.assertEqual(sc["utilities"], 360)
        self.assertEqual(sc["car_truck"], 1500)
        self.assertEqual(sc["meals_50pct"], 150)
        self.assertNotIn("supplies", sc)
        self.assertNotIn("standard_mileage", sc)
        other = {item["description"]: item["amount"] for item in sc["part_v_other"]}
        self.assertEqual(other["Internet & Phone"], 240)
        self.assertEqual(cfg["_unallocated_expenses"], [
            "Office Supplies & Equipment",
            "Car & Gas (Fuel)",
        ])
        self.assertFalse(cfg["years"][2024]["schedule_c"].get("vehicle_no_personal_use"))

    def test_ssn_file_must_be_outside_repo_and_is_not_required_for_draft(self):
        cfg = validate_config({
            "client_id": "synthetic_il",
            "filer": {"first_name": "Pat", "last_name": "Lee", "filing_status": "single"},
            "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
            "years": {"2024": {"schedule_c": {"gross_receipts": 1}}},
        })
        with self.assertRaises(ConfigError):
            apply_generation_ssn(cfg, str(Path(__file__).resolve()))
        with tempfile.TemporaryDirectory() as tmp:
            ssn_path = Path(tmp) / "ssn.txt"
            ssn_path.write_text("000000000\n")
            apply_generation_ssn(cfg, str(ssn_path))
            self.assertTrue(identity_complete(cfg))
            self.assertEqual(cfg["filer"]["ssn"], "000-00-0000")


if __name__ == "__main__":
    unittest.main()
