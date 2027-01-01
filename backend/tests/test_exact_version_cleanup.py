import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("TABLE_NAME", "voice-studio-test-table")
os.environ.setdefault("MEDIA_BUCKET", "voice-studio-test-bucket")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import app


class VersionedS3:
    def __init__(self, entries):
        self.entries = list(entries)
        self.list_calls = []
        self.deleted = []
        self.delete_batches = []
        self.delete_errors = []

    def list_object_versions(self, **kwargs):
        self.list_calls.append(dict(kwargs))
        prefix = kwargs["Prefix"]
        page_size = kwargs.get("MaxKeys", 1000)
        matching = [entry for entry in self.entries if entry["Key"].startswith(prefix)]
        page = matching[:page_size]
        return {
            "Versions": [entry for entry in page if not entry.get("DeleteMarker")],
            "DeleteMarkers": [entry for entry in page if entry.get("DeleteMarker")],
            "IsTruncated": len(matching) > page_size,
        }

    def delete_objects(self, **kwargs):
        objects = kwargs["Delete"]["Objects"]
        self.delete_batches.append(list(objects))
        if self.delete_errors:
            return {"Errors": list(self.delete_errors)}
        for item in objects:
            self.deleted.append((item["Key"], item["VersionId"]))
        self.entries = [
            entry for entry in self.entries
            if not any(
                entry["Key"] == item["Key"]
                and entry["VersionId"] == item["VersionId"]
                for item in objects
            )
        ]
        return {"Deleted": list(objects)}


class ExactVersionCleanupTests(unittest.TestCase):
    def entry(self, key, version_id, delete_marker=False):
        return {
            "Key": key,
            "VersionId": version_id,
            "DeleteMarker": delete_marker,
        }

    def test_deletes_large_history_in_bounded_exact_key_batches(self):
        object_key = "raw/user/session/asset"
        entries = [
            self.entry(object_key, f"version-{index}")
            for index in range(1001)
        ]
        entries.extend([
            self.entry(object_key + "-neighbor", "neighbor-version"),
            self.entry(object_key + "/child", "child-version"),
        ])
        fake = VersionedS3(entries)
        with patch.object(app, "s3", fake):
            deleted = app.delete_all_exact_object_versions(object_key)

        self.assertEqual(deleted, 1001)
        self.assertEqual(len(fake.deleted), 1001)
        self.assertEqual([len(batch) for batch in fake.delete_batches], [1000, 1])
        self.assertEqual(len(fake.list_calls), 3)
        self.assertTrue(all(call["MaxKeys"] == 1000 for call in fake.list_calls))
        self.assertEqual(
            [entry["Key"] for entry in fake.entries],
            [object_key + "-neighbor", object_key + "/child"],
        )

    def test_deletes_versions_and_delete_markers(self):
        object_key = "raw/user/session/asset"
        fake = VersionedS3([
            self.entry(object_key, "version-1"),
            self.entry(object_key, "marker-1", delete_marker=True),
        ])
        with patch.object(app, "s3", fake):
            deleted = app.delete_all_exact_object_versions(object_key)
        self.assertEqual(deleted, 2)
        self.assertEqual(fake.entries, [])

    def test_partial_s3_delete_objects_response_remains_retryable(self):
        object_key = "raw/user/session/asset"
        fake = VersionedS3([self.entry(object_key, "version-1")])
        fake.delete_errors = [{"Key": object_key, "VersionId": "version-1", "Code": "InternalError"}]
        with patch.object(app, "s3", fake):
            with self.assertRaises(app.ObjectVersionCleanupIncomplete):
                app.delete_all_exact_object_versions(object_key)
        self.assertEqual(fake.deleted, [])
        self.assertEqual(len(fake.entries), 1)

    def test_malformed_version_id_fails_before_batch_deletion(self):
        object_key = "raw/user/session/asset"
        fake = VersionedS3([self.entry(object_key, "null")])
        with patch.object(app, "s3", fake):
            with self.assertRaises(RuntimeError):
                app.delete_all_exact_object_versions(object_key)
        self.assertEqual(fake.deleted, [])

    def test_revocation_race_does_not_abort_other_reconciliation_work(self):
        from unittest.mock import patch
        session_id = "00000000-0000-4000-8000-000000000001"
        asset_id = "00000000-0000-4000-8000-000000000002"
        consent_id = "00000000-0000-4000-8000-000000000003"
        object_key = f"raw/user/{session_id}/{asset_id}"
        asset = {
            "pk": "USER#user",
            "sk": f"ASSET#{asset_id}",
            "entityType": "ASSET",
            "assetId": asset_id,
            "sessionId": session_id,
            "objectKey": object_key,
            "state": "COMPLETING",
            "updatedAt": "2020-01-01T00:00:00+00:00",
            "expectedSizeBytes": 4096,
        }
        session = {"consentId": consent_id}
        revocation = {"consentId": consent_id, "cleanupState": "REQUESTED"}
        with patch.object(app.table, "scan", return_value={"Items": [asset]}), \
             patch.object(app.table, "get_item", side_effect=[
                 {"Item": session}, {}, {"Item": session}, {"Item": revocation}
             ]), \
             patch.object(app, "find_current_object_version", return_value={
                 "versionId": "version-1", "size": 4096
             }), \
             patch.object(app, "delete_all_exact_object_versions", side_effect=app.ObjectVersionCleanupIncomplete), \
             patch.object(app.table, "update_item") as update:
            summary = app.reconcile_handler({}, None)

        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["recovered"], 0)
        update.assert_not_called()

    def test_batch_budget_exhaustion_is_retryable_not_manual_review(self):
        session_id = "00000000-0000-4000-8000-000000000001"
        asset_id = "00000000-0000-4000-8000-000000000002"
        object_key = f"raw/user/{session_id}/{asset_id}"
        entries = [
            self.entry(object_key, f"version-{index}")
            for index in range(10001)
        ]
        fake = VersionedS3(entries)
        asset = {
            "pk": "USER#user",
            "sk": f"ASSET#{asset_id}",
            "assetId": asset_id,
            "sessionId": session_id,
            "objectKey": object_key,
            "state": "MEDIA_QA_PASSED",
        }
        with patch.object(app, "s3", fake), patch.object(app.table, "update_item") as update:
            with self.assertRaises(app.ObjectVersionCleanupIncomplete):
                app.cleanup_revoked_asset(asset, {"consentId": "consent"})
        self.assertEqual(len(fake.deleted), 10000)
        self.assertEqual(len(fake.delete_batches), 10)
        self.assertEqual(len(fake.entries), 1)
        update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
