import json
import unittest

from fakes import ASSET, SESSION
from media_inspection import (
    InspectionJob,
    InvalidInspectionJob,
    parse_inspection_job,
    parse_sqs_event,
    parse_sqs_record,
)


BUCKET = "voice-studio-test-bucket"
OWNER = "user-A"
OBJECT_KEY = f"raw/{OWNER}/{SESSION}/{ASSET}"


def valid_payload():
    return {
        "schemaVersion": 1,
        "eventId": "event-123",
        "ownerId": OWNER,
        "sessionId": SESSION,
        "assetId": ASSET,
        "bucket": BUCKET,
        "objectKey": OBJECT_KEY,
        "versionId": "version-1",
    }


class MediaInspectionContractTests(unittest.TestCase):
    def test_parses_valid_versioned_job(self):
        job = parse_inspection_job(valid_payload(), BUCKET)
        self.assertIsInstance(job, InspectionJob)
        self.assertEqual(job.object_key, OBJECT_KEY)
        self.assertEqual(job.version_id, "version-1")

    def test_rejects_wrong_bucket(self):
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(valid_payload(), "unexpected-bucket")

    def test_rejects_object_key_from_another_owner(self):
        payload = valid_payload()
        payload["objectKey"] = payload["objectKey"].replace("user-A", "user-B")
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

    def test_rejects_object_key_with_mismatched_resource_id(self):
        payload = valid_payload()
        payload["objectKey"] = f"raw/{OWNER}/{SESSION}/44444444-4444-4444-4444-444444444444"
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

    def test_rejects_unknown_or_missing_fields(self):
        payload = valid_payload()
        payload["arbitraryKey"] = "not-allowed"
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

        payload = valid_payload()
        del payload["versionId"]
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

    def test_rejects_boolean_or_unknown_schema_version(self):
        for version in (True, 2, 1.0):
            payload = valid_payload()
            payload["schemaVersion"] = version
            with self.subTest(version=version):
                with self.assertRaises(InvalidInspectionJob):
                    parse_inspection_job(payload, BUCKET)

    def test_rejects_event_ids_with_control_or_path_characters(self):
        for event_id in ("event\\nforged", "../foreign-event", "event id"):
            payload = valid_payload()
            payload["eventId"] = event_id
            with self.subTest(event_id=event_id):
                with self.assertRaises(InvalidInspectionJob):
                    parse_inspection_job(payload, BUCKET)

    def test_rejects_missing_version_id_and_oversized_fields(self):
        payload = valid_payload()
        payload["versionId"] = ""
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

        payload = valid_payload()
        payload["eventId"] = "x" * 129
        with self.assertRaises(InvalidInspectionJob):
            parse_inspection_job(payload, BUCKET)

    def test_parses_one_sqs_record(self):
        job = parse_sqs_record({"body": json.dumps(valid_payload())}, BUCKET)
        self.assertEqual(job.event_id, "event-123")

    def test_rejects_malformed_sqs_body(self):
        with self.assertRaises(InvalidInspectionJob):
            parse_sqs_record({"body": "not-json"}, BUCKET)

    def test_validates_entire_sqs_batch_before_returning_jobs(self):
        event = {
            "Records": [
                {"body": json.dumps(valid_payload())},
                {"body": json.dumps({**valid_payload(), "bucket": "foreign-bucket"})},
            ]
        }
        with self.assertRaises(InvalidInspectionJob):
            parse_sqs_event(event, BUCKET)

    def test_rejects_empty_or_malformed_sqs_event(self):
        for event in ({}, {"Records": []}, {"Records": "not-a-list"}):
            with self.subTest(event=event):
                with self.assertRaises(InvalidInspectionJob):
                    parse_sqs_event(event, BUCKET)


if __name__ == "__main__":
    unittest.main()
