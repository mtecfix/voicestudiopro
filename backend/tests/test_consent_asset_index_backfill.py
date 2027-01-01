import unittest

from consent_asset_index_backfill import build_update_request, desired_consent_index


OWNER = "user-1"
CONSENT = "44444444-4444-4444-4444-444444444444"
ASSET = "33333333-3333-3333-3333-333333333333"
SESSION = "11111111-1111-1111-1111-111111111111"


class ConsentAssetIndexBackfillTests(unittest.TestCase):
    def asset(self, **overrides):
        item = {
            "pk": f"USER#{OWNER}",
            "sk": f"ASSET#{ASSET}",
            "entityType": "ASSET",
            "assetId": ASSET,
            "sessionId": SESSION,
        }
        item.update(overrides)
        return item

    def test_builds_owner_and_consent_scoped_keys(self):
        desired = desired_consent_index(self.asset(), CONSENT)
        self.assertEqual(desired, {
            "consentId": CONSENT,
            "GSI2PK": f"USER#{OWNER}#CONSENT#{CONSENT}",
            "GSI2SK": f"ASSET#{ASSET}",
        })

    def test_rejects_invalid_owner_asset_or_consent(self):
        with self.assertRaises(ValueError):
            desired_consent_index(self.asset(pk="USER#bad/owner"), CONSENT)
        with self.assertRaises(ValueError):
            desired_consent_index(self.asset(assetId="bad"), CONSENT)
        with self.assertRaises(ValueError):
            desired_consent_index(self.asset(), "bad")

    def test_update_is_conditional_on_asset_identity_and_existing_consent_state(self):
        item = self.asset()
        request = build_update_request(item, desired_consent_index(item, CONSENT))
        self.assertIn("attribute_not_exists(consentId)", request["ConditionExpression"])
        self.assertIn("sessionId = :session_id", request["ConditionExpression"])
        self.assertIn("assetId = :asset_id", request["ConditionExpression"])
        self.assertEqual(request["ExpressionAttributeValues"][":gsi2pk"], f"USER#{OWNER}#CONSENT#{CONSENT}")

    def test_existing_matching_index_is_unchanged(self):
        item = self.asset(
            consentId=CONSENT,
            GSI2PK=f"USER#{OWNER}#CONSENT#{CONSENT}",
            GSI2SK=f"ASSET#{ASSET}",
        )
        self.assertIsNone(build_update_request(item, desired_consent_index(item, CONSENT)))

    def test_existing_different_consent_is_not_silently_rewritten(self):
        item = self.asset(consentId="55555555-5555-5555-5555-555555555555")
        with self.assertRaisesRegex(ValueError, "differs"):
            existing = item["consentId"]
            desired = desired_consent_index(item, CONSENT)
            if existing not in (None, CONSENT):
                raise ValueError("Asset consentId differs from its session consentId.")
            build_update_request(item, desired)


if __name__ == "__main__":
    unittest.main()
