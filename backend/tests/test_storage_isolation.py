import unittest

import app


class PerUserStorageIsolationTests(unittest.TestCase):
    def test_builds_deterministic_owner_scoped_key(self):
        key = app.build_asset_object_key(
            "cognito-subject-A",
            "11111111-1111-4111-8111-111111111111",
            "22222222-2222-4222-8222-222222222222",
        )
        self.assertEqual(
            key,
            "raw/cognito-subject-A/11111111-1111-4111-8111-111111111111/"
            "22222222-2222-4222-8222-222222222222",
        )

    def test_rejects_owner_path_injection(self):
        for owner in ("../other-user", "user/other", "user\\other", "", None):
            with self.subTest(owner=owner):
                with self.assertRaises(ValueError):
                    app.user_storage_prefix(owner)

    def test_rejects_invalid_resource_identifiers(self):
        with self.assertRaises(ValueError):
            app.build_asset_object_key("user-A", "not-a-session-id", "22222222-2222-4222-8222-222222222222")
        with self.assertRaises(ValueError):
            app.build_asset_object_key("user-A", "11111111-1111-4111-8111-111111111111", "../foreign-asset")

    def test_persisted_key_must_match_authenticated_owner_and_resource_ids(self):
        asset = {
            "sessionId": "11111111-1111-4111-8111-111111111111",
            "assetId": "22222222-2222-4222-8222-222222222222",
            "objectKey": "raw/user-A/11111111-1111-4111-8111-111111111111/22222222-2222-4222-8222-222222222222",
        }
        self.assertEqual(app.owned_asset_object_key("user-A", asset), asset["objectKey"])
        with self.assertRaises(RuntimeError):
            app.owned_asset_object_key("user-B", asset)

    def test_persisted_key_must_match_session_and_asset_ids(self):
        asset = {
            "sessionId": "11111111-1111-4111-8111-111111111111",
            "assetId": "22222222-2222-4222-8222-222222222222",
            "objectKey": "raw/user-A/11111111-1111-4111-8111-111111111111/foreign-asset",
        }
        with self.assertRaises(RuntimeError):
            app.owned_asset_object_key("user-A", asset)

    def test_background_key_owner_comes_from_partition_key(self):
        asset = {
            "pk": "USER#user-A",
            "sk": "ASSET#22222222-2222-4222-8222-222222222222",
            "sessionId": "11111111-1111-4111-8111-111111111111",
            "assetId": "22222222-2222-4222-8222-222222222222",
            "objectKey": "raw/user-A/11111111-1111-4111-8111-111111111111/22222222-2222-4222-8222-222222222222",
        }
        self.assertEqual(app.reconcile_asset_object_key(asset), asset["objectKey"])
        asset["objectKey"] = asset["objectKey"].replace("user-A", "user-B")
        with self.assertRaises(RuntimeError):
            app.reconcile_asset_object_key(asset)

    def test_reconciliation_rejects_asset_sort_key_mismatch(self):
        from fakes import ASSET, SESSION

        asset = {
            "pk": "USER#user-A",
            "sk": "ASSET#another-asset",
            "sessionId": SESSION,
            "assetId": ASSET,
            "objectKey": f"raw/user-A/{SESSION}/{ASSET}",
        }
        with self.assertRaises(RuntimeError):
            app.reconcile_asset_object_key(asset)

    def test_reconciliation_fails_closed_before_s3_for_sort_key_mismatch(self):
        from unittest import mock
        from fakes import ASSET, SESSION, FakeS3, FakeTable, records

        items = records(user="user-A")
        items[1]["sk"] = "ASSET#different-asset"
        items[1]["state"] = "COMPLETING"
        items[1]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        table = FakeTable(*items)
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            with mock.patch.object(storage, "list_object_versions", wraps=storage.list_object_versions) as listing:
                result = app.reconcile_handler({}, None)

        self.assertEqual(result["failed"], 1)
        listing.assert_not_called()
        self.assertEqual(storage.aborted, [])
        self.assertEqual(storage.deleted, [])

    def test_account_cannot_cancel_another_accounts_asset(self):
        from unittest import mock
        from fakes import FakeS3, FakeTable, event, records

        table = FakeTable(*records(user="user-A"))
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel",
                user="user-B",
            ), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(storage.aborted, [])

    def test_account_cannot_create_upload_intent_for_another_accounts_session(self):
        from unittest import mock
        from fakes import FakeS3, FakeTable, event, records

        table = FakeTable(*records(user="user-A"))
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            with mock.patch.object(storage, "create_multipart_upload", create=True) as create:
                result = app.handler(event(
                    "POST /recording-sessions/{sessionId}/assets",
                    user="user-B",
                    body={
                        "contentType": "audio/webm",
                        "expectedSizeBytes": 4096,
                        "segmentId": "segment-01",
                    },
                ), None)

        self.assertEqual(result["statusCode"], 404)
        create.assert_not_called()

    def test_account_cannot_resume_another_accounts_upload_or_mint_presigned_urls(self):
        from unittest import mock
        from fakes import FakeS3, FakeTable, event, records

        table = FakeTable(*records(user="user-A"))
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/resume",
                user="user-B",
            ), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(storage.presigned, [])
        self.assertEqual(storage.aborted, [])

    def test_account_cannot_complete_another_accounts_upload(self):
        from unittest import mock
        from fakes import FakeS3, FakeTable, event, records

        table = FakeTable(*records(user="user-A"))
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/complete",
                user="user-B",
                body={"parts": [{"partNumber": 1, "etag": '"0123456789abcdef0123456789abcdef"'}]},
            ), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(storage.completed, [])
        self.assertEqual(storage.deleted, [])

    def test_corrupt_foreign_object_key_fails_closed_on_resume(self):
        from unittest import mock
        from fakes import ASSET, SESSION, FakeS3, FakeTable, event, records

        items = records(user="user-A")
        items[1]["objectKey"] = f"raw/user-B/{SESSION}/{ASSET}"
        table = FakeTable(*items)
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/resume",
                user="user-A",
            ), None)
        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(storage.presigned, [])
        self.assertEqual(storage.aborted, [])

    def test_corrupt_foreign_object_key_fails_closed_on_complete(self):
        from unittest import mock
        from fakes import ASSET, SESSION, FakeS3, FakeTable, event, records

        items = records(user="user-A")
        items[1]["objectKey"] = f"raw/user-B/{SESSION}/{ASSET}"
        table = FakeTable(*items)
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/complete",
                user="user-A",
                body={"parts": [{"partNumber": 1, "etag": '"0123456789abcdef0123456789abcdef"'}]},
            ), None)
        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(storage.completed, [])
        self.assertEqual(storage.deleted, [])
        self.assertEqual(storage.aborted, [])

    def test_corrupt_foreign_object_key_fails_closed_before_s3(self):
        from unittest import mock
        from fakes import ASSET, SESSION, FakeS3, FakeTable, event, records

        items = records(user="user-A")
        items[1]["objectKey"] = f"raw/user-B/{SESSION}/{ASSET}"
        table = FakeTable(*items)
        storage = FakeS3()
        with mock.patch.object(app, "table", table), mock.patch.object(app, "s3", storage):
            result = app.handler(event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel",
                user="user-A",
            ), None)
        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(storage.aborted, [])


if __name__ == "__main__":
    unittest.main()
