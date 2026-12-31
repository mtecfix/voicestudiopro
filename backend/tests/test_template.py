import pathlib
import unittest

TEMPLATE = (pathlib.Path(__file__).parents[2] / "template.yaml").read_text()


class TemplateSafetyTests(unittest.TestCase):
    def test_api_role_cannot_read_raw_object_bytes(self):
        # Only the API function: the post-scan worker that follows it is allowed to read.
        api_policy = TEMPLATE.split("  RecordingApiFunction:", 1)[1].split("\n  MediaInspectionFunction:", 1)[0]
        # Whole lines, so that s3:GetObjectVersionTagging does not match.
        self.assertNotIn("- s3:GetObject\n", api_policy)
        self.assertNotIn("- s3:GetObjectVersion\n", api_policy)

    def test_self_sign_up_is_off_by_default(self):
        self.assertIn("AllowSelfSignUp:\n    Type: String\n    Default: 'false'", TEMPLATE)
        self.assertNotIn("AllowAdminCreateUserOnly: false", TEMPLATE)

    def test_upload_reconciliation_is_scheduled(self):
        self.assertIn("Handler: backend.app.reconcile_handler", TEMPLATE)
        self.assertIn("Schedule: rate(5 minutes)", TEMPLATE)
        self.assertIn("- s3:AbortMultipartUpload", TEMPLATE)
        self.assertIn("- dynamodb:Scan", TEMPLATE)
        self.assertIn("- dynamodb:GetItem", TEMPLATE)
        self.assertIn("- dynamodb:UpdateItem", TEMPLATE)
        self.assertIn("- s3:ListBucketVersions", TEMPLATE)
        self.assertIn("- s3:DeleteObjectVersion", TEMPLATE)
        reconciliation_policy = TEMPLATE.split("  UploadReconciliationFunction:", 1)[1].split("  RecordingApiFunction:", 1)[0]
        self.assertNotIn("- s3:DeleteObject\n", reconciliation_policy)
        self.assertNotIn("s3:GetObject", reconciliation_policy)
        self.assertNotIn("s3:GetObjectVersion", reconciliation_policy)
        self.assertIn("- s3:GetObjectVersionTagging", reconciliation_policy)
        self.assertIn("s3:prefix: raw/*", TEMPLATE)

    def test_recording_api_role_uses_minimum_dynamodb_and_s3_actions(self):
        api_policy = TEMPLATE.split("  RecordingApiFunction:", 1)[1].split("\nOutputs:", 1)[0]

        self.assertNotIn("DynamoDBCrudPolicy", api_policy)
        self.assertNotIn("dynamodb:Scan", api_policy)
        self.assertNotIn("dynamodb:DeleteItem", api_policy)
        self.assertNotIn("s3:DeleteObject", api_policy)
        self.assertNotIn("s3:DeleteObjectVersion", api_policy)
        for action in ("dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"):
            self.assertIn(f"- {action}", api_policy)
        for action in ("s3:AbortMultipartUpload", "s3:ListMultipartUploadParts", "s3:PutObject"):
            self.assertIn(f"- {action}", api_policy)

    def test_authenticated_dataset_qa_route_is_exposed(self):
        self.assertIn("Path: /recording-sessions/{sessionId}/qa", TEMPLATE)
        self.assertIn("Method: GET", TEMPLATE)

    def test_old_object_versions_expire(self):
        self.assertIn("NoncurrentVersionExpiration", TEMPLATE)


if __name__ == "__main__":
    unittest.main()
