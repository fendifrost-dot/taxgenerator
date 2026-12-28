"""Schedule C lines B, E, 32a/32b, and 46/47a/47b."""
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from taxgenerator.__main__ import main
from taxgenerator.stored_client import config_from_stored


FORMS = Path(__file__).resolve().parent.parent / "public" / "irs-forms"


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


def _field_rect(year, leaf):
    data = json.loads((FORMS / f"1040sc_{year}.fields.json").read_text())
    for fld in data["fields"].values():
        got = fld["id"].split(".")[-1].replace("[", "_").replace("]", "")
        if got == leaf:
            return fld["rect"]
    raise AssertionError(f"missing {leaf} on 1040sc {year}")


def _has_x(page, rect):
    """True when an overlay X is centered on this checkbox.

    The drawn X is taller than the 8-point box, so matching uses the mark
    center rather than requiring the glyph to sit inside the widget rect.
    """
    height = page.rect.height
    box_cx = (rect[0] + rect[2]) / 2
    box_cy = height - (rect[1] + rect[3]) / 2
    for word in page.get_text("words"):
        if word[4] != "X":
            continue
        cx = (word[0] + word[2]) / 2
        cy = (word[1] + word[3]) / 2
        if abs(cx - box_cx) <= 6 and abs(cy - box_cy) <= 6:
            return True
    return False


def _naics_digits(page):
    digits = []
    for word in page.get_text("words"):
        if word[0] > 450 and 110 < word[1] < 140 and word[4].isdigit() and len(word[4]) == 1:
            digits.append((word[0], word[4]))
    return "".join(digit for _, digit in sorted(digits))


def _schedule_pages(doc):
    pages = [page for page in doc if "Profit or Loss From Business" in page.get_text()
             or "Information on Your Vehicle" in page.get_text()]
    if len(pages) < 2:
        raise AssertionError("Schedule C pages were not found")
    return pages[0], pages[1]


class ScheduleCRemainingTests(unittest.TestCase):
    def test_stored_client_loads_header_and_part_iv_answers(self):
        cfg = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "business_code": "541600",
            "business_address_street": "1 East Erie St. Unit 525-4316",
            "business_address_city_state_zip": "Chicago, IL 60611",
            "all_investment_at_risk": True,
            "another_vehicle_personal_use": "yes",
            "vehicle_evidence": "yes",
            "vehicle_evidence_written": "yes",
            "manual_income": [{"type": "business_income", "amount": 1000}],
            "entered_expenses": [],
        }}, 2024)
        sc = cfg["schedule_c"]
        self.assertEqual(sc["naics_code"], "541600")
        self.assertEqual(sc["biz_address"], "1 East Erie St. Unit 525-4316")
        self.assertEqual(sc["biz_csz"], "Chicago, IL 60611")
        self.assertIs(sc["all_investment_at_risk"], True)
        self.assertEqual(sc["another_vehicle_personal_use"], "yes")
        self.assertEqual(sc["vehicle_evidence"], "yes")
        self.assertEqual(sc["vehicle_evidence_written"], "yes")

        nested = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "schedule_c": {
                "business_code": "541600",
                "business_address_street": "9 Oak Ave",
                "business_address_city_state_zip": "Chicago, IL 60611",
                "all_investment_at_risk": False,
                "another_vehicle_personal_use": "no",
                "vehicle_evidence": "no",
                "vehicle_evidence_written": "no",
            },
            "manual_income": [{"type": "business_income", "amount": 1000}],
            "entered_expenses": [],
        }}, 2023)
        nested_sc = nested["schedule_c"]
        self.assertEqual(nested_sc["naics_code"], "541600")
        self.assertEqual(nested_sc["biz_address"], "9 Oak Ave")
        self.assertIs(nested_sc["all_investment_at_risk"], False)
        self.assertEqual(nested_sc["another_vehicle_personal_use"], "no")
        self.assertEqual(nested_sc["vehicle_evidence"], "no")
        self.assertEqual(nested_sc["vehicle_evidence_written"], "no")

        omitted = config_from_stored(_client(), {"workflow_state": {
            "filer": {"filing_status": "single"},
            "manual_income": [{"type": "business_income", "amount": 1000}],
            "entered_expenses": [],
        }}, 2025)
        for key in (
            "naics_code", "biz_address", "biz_csz", "all_investment_at_risk",
            "another_vehicle_personal_use", "vehicle_evidence", "vehicle_evidence_written",
        ):
            self.assertNotIn(key, omitted["schedule_c"])

    def test_schedule_c_prints_lines_b_e_32a_46_and_47(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            out = Path(tmp) / "out"
            for year in (2023, 2024, 2025):
                path.write_text(json.dumps({
                    "client_id": "remaining_example",
                    "filer": {
                        "first_name": "Pat",
                        "last_name": "Lee",
                        "ssn": "000-00-0000",
                        "filing_status": "single",
                    },
                    "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                    "schedule_c": {
                        "principal_business": "",
                        "naics_code": "541600",
                        "biz_address": "1 East Erie St. Unit 525-4316",
                        "biz_csz": "Chicago, IL 60611",
                        "all_investment_at_risk": True,
                        "another_vehicle_personal_use": "yes",
                        "vehicle_evidence": "yes",
                        "vehicle_evidence_written": "yes",
                    },
                    "years": {str(year): {"schedule_c": {
                        "gross_receipts": 1000,
                        "advertising": 4000,
                    }}},
                }))
                self.assertEqual(main(["--client", str(path), "--year", str(year), "--out", str(out)]), 0)
                doc = pymupdf.open(out / f"remaining_example_{year}_RETURN.pdf")
                page1, page2 = _schedule_pages(doc)
                text1 = page1.get_text()
                self.assertEqual(_naics_digits(page1), "541600")
                self.assertIn("1 East Erie St. Unit 525-4316", text1)
                self.assertIn("Chicago, IL 60611", text1)
                self.assertTrue(_has_x(page1, _field_rect(year, "c1_7_0")), f"{year} line 32a")
                self.assertFalse(_has_x(page1, _field_rect(year, "c1_7_1")), f"{year} line 32b")
                self.assertTrue(_has_x(page2, _field_rect(year, "c2_6_0")), f"{year} line 46 yes")
                self.assertFalse(_has_x(page2, _field_rect(year, "c2_6_1")), f"{year} line 46 no")
                self.assertTrue(_has_x(page2, _field_rect(year, "c2_7_0")), f"{year} line 47a yes")
                self.assertFalse(_has_x(page2, _field_rect(year, "c2_7_1")), f"{year} line 47a no")
                self.assertTrue(_has_x(page2, _field_rect(year, "c2_8_0")), f"{year} line 47b yes")
                self.assertFalse(_has_x(page2, _field_rect(year, "c2_8_1")), f"{year} line 47b no")

    def test_omitted_answers_and_profit_leave_boxes_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            path.write_text(json.dumps({
                "client_id": "blank_example",
                "filer": {
                    "first_name": "Pat",
                    "last_name": "Lee",
                    "ssn": "000-00-0000",
                    "filing_status": "single",
                },
                "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                "schedule_c": {
                    "principal_business": "",
                    "all_investment_at_risk": True,
                },
                "years": {"2024": {"schedule_c": {"gross_receipts": 20000}}},
            }))
            out = Path(tmp) / "out"
            self.assertEqual(main(["--client", str(path), "--year", "2024", "--out", str(out)]), 0)
            doc = pymupdf.open(out / "blank_example_2024_RETURN.pdf")
            page1, page2 = _schedule_pages(doc)
            self.assertFalse(_has_x(page1, _field_rect(2024, "c1_7_0")))
            self.assertFalse(_has_x(page1, _field_rect(2024, "c1_7_1")))
            for leaf in ("c2_6_0", "c2_6_1", "c2_7_0", "c2_7_1", "c2_8_0", "c2_8_1"):
                self.assertFalse(_has_x(page2, _field_rect(2024, leaf)), leaf)

            path.write_text(json.dumps({
                "client_id": "blank_example",
                "filer": {
                    "first_name": "Pat",
                    "last_name": "Lee",
                    "ssn": "000-00-0000",
                    "filing_status": "single",
                },
                "address": {"street": "1 Main St", "city": "Example", "state": "IL", "zip": "60601"},
                "schedule_c": {
                    "principal_business": "",
                    "all_investment_at_risk": False,
                    "another_vehicle_personal_use": "no",
                    "vehicle_evidence": "no",
                    "vehicle_evidence_written": "no",
                },
                "years": {"2024": {"schedule_c": {
                    "gross_receipts": 1000,
                    "advertising": 4000,
                }}},
            }))
            self.assertEqual(main([
                "--client", str(path), "--year", "2024", "--out", str(out),
                "--filename", "loss_no.pdf",
            ]), 0)
            loss = pymupdf.open(out / "loss_no.pdf")
            loss1, loss2 = _schedule_pages(loss)
            self.assertFalse(_has_x(loss1, _field_rect(2024, "c1_7_0")))
            self.assertTrue(_has_x(loss1, _field_rect(2024, "c1_7_1")))
            self.assertTrue(_has_x(loss2, _field_rect(2024, "c2_6_1")))
            self.assertTrue(_has_x(loss2, _field_rect(2024, "c2_7_1")))
            self.assertTrue(_has_x(loss2, _field_rect(2024, "c2_8_1")))


if __name__ == "__main__":
    unittest.main()
