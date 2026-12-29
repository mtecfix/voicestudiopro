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
            "sessionId": "11111111-1111-4111-8111-111111111111",
            "assetId": "22222222-2222-4222-8222-222222222222",
            "objectKey": "raw/user-A/11111111-1111-4111-8111-111111111111/22222222-2222-4222-8222-222222222222",
        }
        self.assertEqual(app.reconcile_asset_object_key(asset), asset["objectKey"])
        asset["objectKey"] = asset["objectKey"].replace("user-A", "user-B")
        with self.assertRaises(RuntimeError):
            app.reconcile_asset_object_key(asset)


if __name__ == "__main__":
    unittest.main()
