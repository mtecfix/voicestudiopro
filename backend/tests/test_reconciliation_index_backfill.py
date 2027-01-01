import unittest

from fakes import ASSET, CONSENT

import reconciliation_index_backfill as backfill


class ReconciliationIndexBackfillTests(unittest.TestCase):
    def test_pending_upload_gets_asset_work_keys(self):
        item = {
            "entityType": "ASSET",
            "assetId": ASSET,
            "state": "UPLOAD_PENDING",
            "createdAt": "2027-01-01T00:00:00+00:00",
        }
        self.assertEqual(
            backfill.desired_index_keys(item),
            {
                "GSI1PK": "RECONCILE#ASSET",
                "GSI1SK": f"2027-01-01T00:00:00+00:00#{ASSET}",
            },
        )

    def test_uploaded_asset_is_indexed_only_while_dispatch_is_pending(self):
        item = {
            "entityType": "ASSET",
            "assetId": ASSET,
            "state": "UPLOADED",
            "inspectionDispatchState": "PENDING",
            "updatedAt": "2027-01-01T00:01:00+00:00",
        }
        self.assertEqual(backfill.desired_index_keys(item)["GSI1PK"], "RECONCILE#ASSET")
        item["inspectionDispatchState"] = "QUEUED"
        self.assertIsNone(backfill.desired_index_keys(item))

    def test_terminal_asset_is_not_indexed(self):
        item = {"entityType": "ASSET", "assetId": ASSET, "state": "CANCELED"}
        self.assertIsNone(backfill.desired_index_keys(item))

    def test_pending_and_manual_revocation_are_indexed_but_complete_is_not(self):
        item = {
            "pk": "USER#owner-1",
            "entityType": "CONSENT_REVOCATION",
            "consentId": CONSENT,
            "cleanupState": "MANUAL_REVIEW",
            "revokedAt": "2027-01-01T00:00:00+00:00",
        }
        self.assertEqual(
            backfill.desired_index_keys(item),
            {
                "GSI1PK": "RECONCILE#REVOCATION",
                "GSI1SK": f"2027-01-01T00:00:00+00:00#owner-1#{CONSENT}",
            },
        )
        item["cleanupState"] = "COMPLETE"
        self.assertIsNone(backfill.desired_index_keys(item))

    def test_malformed_active_timestamp_fails_closed(self):
        item = {
            "entityType": "ASSET",
            "assetId": ASSET,
            "state": "COMPLETING",
            "updatedAt": "not-a-timestamp",
        }
        with self.assertRaises(ValueError):
            backfill.desired_index_keys(item)

    def test_active_update_is_conditional_on_observed_lifecycle_state(self):
        item = {
            "pk": "USER#owner-1",
            "sk": f"ASSET#{ASSET}",
            "entityType": "ASSET",
            "assetId": ASSET,
            "state": "UPLOADED",
            "inspectionDispatchState": "PENDING",
            "updatedAt": "2027-01-01T00:00:00+00:00",
        }
        request = backfill.build_update_request(
            item,
            {"GSI1PK": "RECONCILE#ASSET", "GSI1SK": f"2027-01-01T00:00:00+00:00#{ASSET}"},
        )
        self.assertIn("#state = :state", request["ConditionExpression"])
        self.assertIn("inspectionDispatchState = :dispatch_state", request["ConditionExpression"])
        self.assertEqual(request["ExpressionAttributeValues"][":gsi1pk"], "RECONCILE#ASSET")

    def test_legacy_revocation_without_cleanup_state_uses_absence_condition(self):
        item = {
            "pk": "USER#owner-1",
            "sk": f"REVOCATION#{CONSENT}",
            "entityType": "CONSENT_REVOCATION",
            "consentId": CONSENT,
            "revokedAt": "2027-01-01T00:00:00+00:00",
        }
        request = backfill.build_update_request(
            item,
            {
                "GSI1PK": "RECONCILE#REVOCATION",
                "GSI1SK": f"2027-01-01T00:00:00+00:00#owner-1#{CONSENT}",
            },
        )
        self.assertIn("attribute_not_exists(cleanupState)", request["ConditionExpression"])

    def test_terminal_update_removes_only_index_keys(self):
        item = {
            "pk": "USER#owner-1",
            "sk": f"ASSET#{ASSET}",
            "entityType": "ASSET",
            "assetId": ASSET,
            "state": "CANCELED",
            "GSI1PK": "RECONCILE#ASSET",
            "GSI1SK": f"2027-01-01T00:00:00+00:00#{ASSET}",
        }
        request = backfill.build_update_request(item, None)
        self.assertEqual(request["UpdateExpression"], "REMOVE GSI1PK, GSI1SK")
        self.assertEqual(request["ExpressionAttributeNames"], {"#state": "state"})


if __name__ == "__main__":
    unittest.main()
