import json
import os
import sys
import unittest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("TABLE_NAME", "voice-studio-test-table")
os.environ.setdefault("MEDIA_BUCKET", "voice-studio-test-bucket")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import app


class RequestParsingTests(unittest.TestCase):
    def test_parse_json_object(self):
        self.assertEqual(app.parse_body({"body": '{"hello":"world"}'}), {"hello": "world"})

    def test_reject_non_object_json(self):
        with self.assertRaises(ValueError):
            app.parse_body({"body": '["not","an","object"]'})

    def test_reject_malformed_json(self):
        with self.assertRaises(ValueError):
            app.parse_body({"body": "{"})

    def test_extract_verified_subject(self):
        event = {
            "requestContext": {
                "authorizer": {"jwt": {"claims": {"sub": "user-123"}}}
            }
        }
        self.assertEqual(app.user_id(event), "user-123")

    def test_missing_subject_is_rejected(self):
        with self.assertRaises(PermissionError):
            app.user_id({"requestContext": {}})

    def test_response_is_non_cacheable_json(self):
        result = app.response(201, {"state": "CREATED"})
        self.assertEqual(result["statusCode"], 201)
        self.assertEqual(result["headers"]["cache-control"], "no-store")
        self.assertEqual(json.loads(result["body"]), {"state": "CREATED"})


class ConsentValidationTests(unittest.TestCase):
    def consent_event(self, purposes):
        return {
            "routeKey": "POST /consent-records",
            "requestContext": {
                "http": {"method": "POST"},
                "authorizer": {"jwt": {"claims": {"sub": "test-user"}}},
            },
            "body": json.dumps({
                "speakerType": "own_voice",
                "termsVersion": "voice-consent-1",
                "purposes": purposes,
                "authorizationConfirmed": True,
            }),
        }

    def test_consent_record_rejects_unknown_purpose(self):
        result = app.handler(self.consent_event(["record_everything"]), None)
        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "INVALID_PURPOSES")

    def test_consent_record_rejects_non_string_purpose(self):
        result = app.handler(self.consent_event([{}]), None)
        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "INVALID_PURPOSES")


if __name__ == "__main__":
    unittest.main()
