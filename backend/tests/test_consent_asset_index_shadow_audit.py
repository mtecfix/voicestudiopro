import unittest

from fakes import ASSET, CONSENT, SESSION  # Adds backend to sys.path for unittest discovery.

import consent_asset_index_shadow_audit as audit


class ConsentAssetIndexShadowAuditTests(unittest.TestCase):
    def asset(self, **overrides):
        item = {
            "pk": "USER#user-1",
            "sk": f"ASSET#{ASSET}",
            "entityType": "ASSET",
            "assetId": ASSET,
            "sessionId": SESSION,
            "state": "COMPLETE",
        }
        item.update(overrides)
        return item

    def session(self, **overrides):
        item = {"entityType": "SESSION", "consentId": CONSENT}
        item.update(overrides)
        return item

    def test_expected_keys_derive_from_session_for_terminal_asset(self):
        entry = audit.expected_index_entry(self.asset(), self.session())
        self.assertEqual(entry["GSI2PK"], f"USER#user-1#CONSENT#{CONSENT}")
        self.assertEqual(entry["GSI2SK"], f"ASSET#{ASSET}")

    def test_legacy_asset_without_consent_id_is_still_expected(self):
        entry = audit.expected_index_entry(self.asset(consentId=None), self.session())
        self.assertEqual(entry["GSI2PK"], f"USER#user-1#CONSENT#{CONSENT}")

    def test_mismatched_asset_consent_is_malformed(self):
        with self.assertRaisesRegex(ValueError, "differs"):
            audit.expected_index_entry(
                self.asset(consentId="55555555-5555-5555-5555-555555555555"),
                self.session(),
            )

    def test_missing_session_is_malformed(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            audit.expected_index_entry(self.asset(), None)

    def test_comparison_reports_missing_unexpected_and_wrong_keys(self):
        expected = [
            {"pk": "USER#u", "sk": "ASSET#a", "GSI2PK": "expected", "GSI2SK": "ASSET#a"},
            {"pk": "USER#u", "sk": "ASSET#b", "GSI2PK": "expected", "GSI2SK": "ASSET#b"},
        ]
        actual = [
            {"pk": "USER#u", "sk": "ASSET#a", "GSI2PK": "wrong", "GSI2SK": "wrong"},
            {"pk": "USER#u", "sk": "ASSET#c", "GSI2PK": "stale", "GSI2SK": "ASSET#c"},
        ]
        result = audit.compare_entries(expected, actual)
        self.assertEqual(result["missing_count"], 1)
        self.assertEqual(result["unexpected_count"], 1)
        self.assertEqual(result["wrong_key_count"], 1)


    def test_audit_queries_existing_noncanonical_partition_to_find_stale_entries(self):
        class Table:
            def get_item(self, **kwargs):
                return {"Item": {"entityType": "SESSION", "consentId": CONSENT}}

        asset = {
            "pk": "USER#user-1",
            "sk": f"ASSET#{ASSET}",
            "assetId": ASSET,
            "sessionId": SESSION,
            "GSI2PK": "BROKEN-OLD-PARTITION",
        }
        result = audit.read_expected(Table(), [asset])
        self.assertIn("BROKEN-OLD-PARTITION", result["partitions"])
        self.assertIn(f"USER#user-1#CONSENT#{CONSENT}", result["partitions"])

    def test_capacity_units_defaults_to_zero(self):
        self.assertEqual(audit.capacity_units({}), 0.0)
        self.assertEqual(audit.capacity_units({"ConsumedCapacity": {"CapacityUnits": 3}}), 3.0)


if __name__ == "__main__":
    unittest.main()
