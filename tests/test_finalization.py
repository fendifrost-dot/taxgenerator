"""Schedule C lines I/J, office expense, and Form 1040 occupation."""
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from taxgenerator.__main__ import main
from taxgenerator.compute import compute_individual_return
from taxgenerator.stored_client import config_from_stored


def _client():
    return {
        "id": "client-1",
        "first_name": "Pat",
        "last_name": "Lee",
        "filing_status": "single",
        "occupation": "Consultant",
        "street_address": "1 Main St",
        "city": "Example",
        "state": "IL",
        "zip": "60601",
    }


class FinalizationTests(unittest.TestCase):
    def test_stored_1099_answers_and_no_leaves_j_blank(self):
        cfg = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "made_payments_requiring_1099": "no",
            "filed_required_1099s": "yes",
            "manual_income": [{"type": "business_income", "amount": 1000}],
            "entered_expenses": [],
        }}, 2024)
        self.assertEqual(cfg["schedule_c"]["made_payments_requiring_1099"], "no")
        self.assertNotIn("filed_required_1099s", cfg["schedule_c"])
        self.assertNotIn("filed_required_1099s", cfg["years"][2024]["schedule_c"])

        nested = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "schedule_c": {
                "made_payments_requiring_1099": "yes",
                "filed_required_1099s": "no",
            },
            "manual_income": [{"type": "business_income", "amount": 1000}],
            "entered_expenses": [],
        }}, 2024)
        self.assertEqual(nested["schedule_c"]["made_payments_requiring_1099"], "yes")
        self.assertEqual(nested["schedule_c"]["filed_required_1099s"], "no")

    def test_office_supplies_map_to_line_18(self):
        cfg = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "manual_income": [{"type": "business_income", "amount": 10000}],
            "entered_expenses": [
                {"category": "Office Supplies & Equipment", "amount": 3800, "treatment": "business"},
            ],
        }}, 2024)
        sc = cfg["years"][2024]["schedule_c"]
        self.assertEqual(sc["office"], 3800)
        self.assertFalse(sc.get("part_v_other"))
        computed = compute_individual_return(cfg, 2024)
        self.assertEqual(computed["sch_c"]["expenses"]["L18_office"], 3800)

    def test_schedule_c_prints_line_18_and_1040_prints_occupation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            path.write_text(json.dumps({
                "client_id": "office_example",
                "filer": {
                    "first_name": "Pat",
                    "last_name": "Lee",
                    "ssn": "000-00-0000",
                    "filing_status": "single",
                    "occupation": "Consultant",
                },
                "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                "schedule_c": {
                    "principal_business": "",
                    "made_payments_requiring_1099": "no",
                },
                "years": {str(year): {"schedule_c": {
                    "gross_receipts": 20000,
                    "office": 3800,
                }} for year in (2023, 2024, 2025)},
            }))
            out = Path(tmp) / "out"
            for year in (2023, 2024, 2025):
                self.assertEqual(main(["--client", str(path), "--year", str(year), "--out", str(out)]), 0)
                doc = pymupdf.open(out / f"office_example_{year}_RETURN.pdf")
                schedule = next(page.get_text() for page in doc if "Profit or Loss From Business" in page.get_text())
                self.assertIn("3,800", schedule)
                form_page2 = doc[1].get_text()
                self.assertIn("Consultant", form_page2)


if __name__ == "__main__":
    unittest.main()
