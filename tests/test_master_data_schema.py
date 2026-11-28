import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


SCHEMA = json.loads((Path(__file__).parents[1] / "schema/master-data-v1.schema.json").read_text())


class MasterDataSchemaTests(unittest.TestCase):
    def setUp(self):
        self.validator = Draft202012Validator(SCHEMA, format_checker=FormatChecker())

    def test_valid_instrument_requires_provenance(self):
        record = {
            "record_type": "instrument",
            "instrument_id": "nepse:instrument:example",
            "symbol": "TEST",
            "issuer_id": "issuer:example",
            "instrument_type": "equity",
            "exchange": "NEPSE",
            "status": "unknown",
            "valid_from": "2026-01-01",
            "source_record_ids": ["evidence:listing-register"],
        }
        self.assertEqual(list(self.validator.iter_errors(record)), [])

    def test_rejects_instrument_without_evidence(self):
        record = {
            "record_type": "instrument",
            "instrument_id": "nepse:instrument:example",
            "symbol": "TEST",
            "issuer_id": "issuer:example",
            "instrument_type": "equity",
            "exchange": "NEPSE",
            "status": "unknown",
            "valid_from": "2026-01-01",
            "source_record_ids": [],
        }
        self.assertTrue(list(self.validator.iter_errors(record)))

    def test_rejects_lowercase_symbol_and_unknown_fields(self):
        record = {
            "record_type": "instrument",
            "instrument_id": "example",
            "symbol": "test",
            "issuer_id": "issuer:example",
            "instrument_type": "equity",
            "exchange": "NEPSE",
            "status": "active",
            "valid_from": "2026-01-01",
            "source_record_ids": ["evidence:1"],
            "invented_approval": True,
        }
        self.assertTrue(list(self.validator.iter_errors(record)))


if __name__ == "__main__":
    unittest.main()
