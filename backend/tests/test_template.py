import pathlib
import unittest

TEMPLATE = (pathlib.Path(__file__).parents[2] / "template.yaml").read_text()


class TemplateSafetyTests(unittest.TestCase):
    def test_function_can_read_uploaded_objects(self):
        self.assertIn("- s3:GetObject", TEMPLATE)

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
        self.assertIn("- s3:ListBucket", TEMPLATE)
        self.assertIn("- s3:DeleteObjectVersion", TEMPLATE)
        self.assertIn("s3:prefix: raw/*", TEMPLATE)

    def test_authenticated_dataset_qa_route_is_exposed(self):
        self.assertIn("Path: /recording-sessions/{sessionId}/qa", TEMPLATE)
        self.assertIn("Method: GET", TEMPLATE)

    def test_old_object_versions_expire(self):
        self.assertIn("NoncurrentVersionExpiration", TEMPLATE)


if __name__ == "__main__":
    unittest.main()
