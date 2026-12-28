"""Draft configs load without invented identity; 2023 is accepted; packets stay gated."""
import json
import tempfile
import unittest
from pathlib import Path

from taxgenerator.config import (
    ConfigError,
    identity_complete,
    load_client,
    missing_identity_fields,
    validate_config,
)
from taxgenerator.__main__ import main


DRAFT = {
    "client_id": "draft_example",
    "display_name": "Draft Example",
    "filer": {"first_name": "Draft", "last_name": "Example"},
    "years": {"2023": {}, "2024": {}, "2025": {}},
}


class DraftConfigTests(unittest.TestCase):
    def test_draft_loads_without_ssn_status_or_address(self):
        cfg = validate_config(dict(DRAFT, filer=dict(DRAFT["filer"]), years=dict(DRAFT["years"])))
        self.assertEqual(cfg["client_id"], "draft_example")
        self.assertIsNone(cfg["filer"].get("ssn"))
        self.assertIsNone(cfg["filer"].get("filing_status"))
        self.assertFalse(identity_complete(cfg))
        missing = missing_identity_fields(cfg)
        self.assertIn("filer.ssn", missing)
        self.assertIn("filer.filing_status", missing)
        self.assertIn("address.street", missing)

    def test_blank_identity_strings_are_treated_as_unknown(self):
        raw = {
            "client_id": "blank_identity",
            "filer": {
                "first_name": "Pat",
                "last_name": "Lee",
                "ssn": "  ",
                "filing_status": "",
            },
            "address": {"street": "", "city": "", "state": "", "zip": ""},
            "years": {"2023": {}},
        }
        cfg = validate_config(raw)
        self.assertIsNone(cfg["filer"].get("ssn"))
        self.assertIsNone(cfg["filer"].get("filing_status"))
        self.assertFalse(identity_complete(cfg))

    def test_complete_identity_still_normalizes_filing_status(self):
        raw = {
            "client_id": "complete_example",
            "filer": {
                "first_name": "Pat",
                "last_name": "Lee",
                "ssn": "000-00-0000",
                "filing_status": "Single",
            },
            "address": {
                "street": "1 Main St",
                "city": "Example",
                "state": "IL",
                "zip": "60601",
            },
            "years": {"2024": {}},
        }
        cfg = validate_config(raw)
        self.assertEqual(cfg["filer"]["filing_status"], "single")
        self.assertTrue(identity_complete(cfg))

    def test_cli_draft_accepts_2023_without_writing_a_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            path.write_text(json.dumps(DRAFT))
            out = Path(tmp) / "out"
            rc = main([
                "--client", str(path),
                "--year", "2023",
                "--draft",
                "--out", str(out),
            ])
            self.assertEqual(rc, 0)
            self.assertFalse(any(out.glob("*RETURN*")) if out.exists() else True)

    def test_cli_refuses_packet_when_identity_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            path.write_text(json.dumps(DRAFT))
            rc = main([
                "--client", str(path),
                "--year", "2024",
                "--out", str(Path(tmp) / "out"),
            ])
            self.assertEqual(rc, 2)

    def test_cli_refuses_2023_packet_when_identity_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            path.write_text(json.dumps(DRAFT))
            rc = main([
                "--client", str(path),
                "--year", "2023",
                "--out", str(Path(tmp) / "out"),
            ])
            self.assertEqual(rc, 2)

    def test_cli_generates_2023_packet_when_identity_is_complete(self):
        complete = {
            "client_id": "complete_example",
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
            "schedule_c": {
                "entity_name": "Example Co",
                "principal_business": "Consulting",
            },
            "years": {"2023": {"schedule_c": {"gross_receipts": 1000, "supplies": 100}}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "complete.json"
            path.write_text(json.dumps(complete))
            out = Path(tmp) / "out"
            rc = main([
                "--client", str(path),
                "--year", "2023",
                "--out", str(out),
            ])
            self.assertEqual(rc, 0)
            written = list(out.glob("*2023_RETURN.pdf"))
            self.assertEqual(len(written), 1)
            self.assertGreater(written[0].stat().st_size, 1000)

    def test_load_client_from_disk(self):
        repo = Path(__file__).resolve().parents[1]
        cfg = load_client(str(repo / "clients" / "draft_example.json"))
        self.assertFalse(identity_complete(cfg))


if __name__ == "__main__":
    unittest.main()
