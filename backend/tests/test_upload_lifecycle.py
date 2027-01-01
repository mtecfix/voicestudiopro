import json
import unittest
from unittest import mock

from fakes import ASSET, CONSENT, OTHER_SESSION, SESSION, ClientError, FakeS3, FakeTable, event, records

import app

CANCEL = "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel"
COMPLETE = "POST /recording-sessions/{sessionId}/assets/{assetId}/complete"
RESUME = "POST /recording-sessions/{sessionId}/assets/{assetId}/resume"
CREATE_ASSET = "POST /recording-sessions/{sessionId}/assets"
REVOKE = "POST /consent-records/{consentId}/revoke"
PARTS = {"parts": [{"partNumber": 1, "etag": '"0123456789abcdef0123456789abcdef"'}]}
KEY = ("USER#user-1", f"ASSET#{ASSET}")


class FakeQueue:
    def __init__(self):
        self.messages = []
        self.error = None

    def send_message(self, **kwargs):
        if self.error:
            raise self.error
        self.messages.append(kwargs)
        return {"MessageId": f"message-{len(self.messages)}"}


class UploadLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.table, self.s3 = FakeTable(*records()), FakeS3()
        self.table.items[("USER#user-1", "CONSENT#44444444-4444-4444-4444-444444444444")] = {
            "pk": "USER#user-1",
            "sk": "CONSENT#44444444-4444-4444-4444-444444444444",
            "consentId": "44444444-4444-4444-4444-444444444444",
            "state": "ACTIVE",
            "authorizationConfirmed": True,
            "purposes": ["recording_capture"],
        }
        self.queue = FakeQueue()
        for name, fake in (("table", self.table), ("s3", self.s3), ("sqs", self.queue)):
            patcher = mock.patch.object(app, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        queue_patcher = mock.patch.object(app, "inspection_queue_url", "https://sqs.example.test/inspection")
        queue_patcher.start()
        self.addCleanup(queue_patcher.stop)

    def call(self, route, **kwargs):
        if route == COMPLETE:
            kwargs.setdefault("body", PARTS)
        result = app.handler(event(route, **kwargs), None)
        return result["statusCode"], json.loads(result["body"])

    def state(self):
        return self.table.items[KEY]["state"]

    def test_new_asset_persists_owner_scoped_consent_index_keys(self):
        status, payload = self.call(
            CREATE_ASSET,
            body={
                "contentType": "audio/webm",
                "expectedSizeBytes": 4096,
                "segmentId": "segment-01",
            },
        )
        self.assertEqual(status, 201)
        asset = self.table.items[(f"USER#user-1", f"ASSET#{payload['assetId']}")]
        self.assertEqual(asset["consentId"], "44444444-4444-4444-4444-444444444444")
        self.assertEqual(
            asset["GSI2PK"],
            "USER#user-1#CONSENT#44444444-4444-4444-4444-444444444444",
        )
        self.assertEqual(asset["GSI2SK"], f"ASSET#{payload['assetId']}")
        self.assertEqual(asset["GSI1PK"], "RECONCILE#ASSET")
        self.assertTrue(asset["GSI1SK"].endswith(f"#{payload['assetId']}"))

    def test_reconciliation_asset_index_keys_are_time_ordered(self):
        self.assertEqual(
            app.reconcile_asset_index_keys(
                ASSET,
                "2026-12-31T16:00:00+00:00",
            ),
            {
                "GSI1PK": "RECONCILE#ASSET",
                "GSI1SK": "2026-12-31T16:00:00+00:00#33333333-3333-3333-3333-333333333333",
            },
        )
        with self.assertRaises(ValueError):
            app.reconcile_asset_index_keys("../invalid", "2026-12-31T16:00:00+00:00")

    def test_reconciliation_asset_index_update_values_match_expression_placeholders(self):
        self.assertEqual(
            app.reconcile_asset_index_update_values(
                ASSET,
                "2027-01-01T00:00:00+00:00",
            ),
            {
                ":reconcile_pk": "RECONCILE#ASSET",
                ":reconcile_sk": f"2027-01-01T00:00:00+00:00#{ASSET}",
            },
        )

    def test_revocation_index_keys_are_owner_scoped_and_time_ordered(self):
        self.assertEqual(
            app.reconcile_revocation_index_keys(
                "user-1",
                CONSENT,
                "2027-01-01T00:00:00+00:00",
            ),
            {
                "GSI1PK": "RECONCILE#REVOCATION",
                "GSI1SK": f"2027-01-01T00:00:00+00:00#user-1#{CONSENT}",
            },
        )
        with self.assertRaises(ValueError):
            app.reconcile_revocation_index_keys("bad/owner", CONSENT, "2027-01-01T00:00:00+00:00")

    def test_consent_asset_index_keys_are_owner_scoped(self):
        self.assertEqual(
            app.consent_asset_index_keys(
                "user-1",
                "44444444-4444-4444-4444-444444444444",
                ASSET,
            ),
            {
                "GSI2PK": "USER#user-1#CONSENT#44444444-4444-4444-4444-444444444444",
                "GSI2SK": f"ASSET#{ASSET}",
            },
        )
        with self.assertRaises(ValueError):
            app.consent_asset_index_keys(
                "user-1",
                "44444444-4444-4444-4444-444444444444",
                "../other-user-asset",
            )

    def test_supported_audio_container_signatures(self):
        self.assertTrue(app.validate_media_signature("audio/webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 8))
        self.assertTrue(app.validate_media_signature("audio/mp4", b"\x00\x00\x00\x18ftypisom"))
        self.assertTrue(app.validate_media_signature("audio/mpeg", b"ID3\x04\x00\x00"))
        self.assertTrue(app.validate_media_signature("audio/mpeg", b"\xff\xfb\x90\x64"))
        self.assertTrue(app.validate_media_signature("audio/wav", b"RIFF\x24\x00\x00\x00WAVEfmt "))
        self.assertTrue(app.validate_media_signature("audio/x-wav", b"RF64\xff\xff\xff\xffWAVE"))
        self.assertFalse(app.validate_media_signature("audio/webm", b"not a media file"))
        self.assertFalse(app.validate_media_signature("audio/mp4", b"\x00\x00\x00\x18free"))

    def test_completion_does_not_read_raw_object_before_malware_scan(self):
        self.s3.media_header = b"not an audio container"
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 202)
        self.assertEqual(payload["versionId"], "version-1")
        self.assertEqual(self.state(), "UPLOADED")
        self.assertFalse(hasattr(self.s3, "last_get_range"))

    def test_stale_completion_recovery_does_not_read_raw_object(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.head_object = lambda **_: (_ for _ in ()).throw(AssertionError("HeadObject must not be called"))
        self.s3.get_object = lambda **_: (_ for _ in ()).throw(AssertionError("GetObject must not be called"))

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "UPLOADED")

    def test_transient_version_listing_error_leaves_completion_for_retry(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.errors["list_versions"] = ClientError("InternalError")

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.state(), "COMPLETING")

    def test_resume_returns_fresh_urls_only_for_missing_parts(self):
        self.table.items[KEY]["partCount"] = 3
        self.s3.parts = [
            {"PartNumber": 1, "ETag": '"part-one-etag"', "Size": 8 * 1024 * 1024},
            {"PartNumber": 3, "ETag": '"part-three-etag"', "Size": 4096},
        ]
        status, payload = self.call(RESUME)
        self.assertEqual(status, 200)
        self.assertEqual(payload["uploadedParts"], [
            {"partNumber": 1, "etag": '"part-one-etag"'},
            {"partNumber": 3, "etag": '"part-three-etag"'},
        ])
        self.assertEqual([p["partNumber"] for p in payload["missingParts"]], [2])
        self.assertEqual(self.s3.presigned, [("upload_part", 2, 600)])
        self.assertNotIn("uploadId", payload)
        self.assertNotIn("objectKey", payload)

    def test_resume_rejects_wrong_session_and_non_pending_state(self):
        self.assertEqual(self.call(RESUME, session=OTHER_SESSION)[0], 404)
        self.table.items[KEY]["state"] = "COMPLETING"
        self.assertEqual(self.call(RESUME)[0], 409)
        self.assertEqual(self.s3.presigned, [])

    def test_resume_rejects_revoked_consent(self):
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}
        self.assertEqual(self.call(RESUME)[0], 403)
        self.assertEqual(self.s3.presigned, [])

    def test_resume_reports_expired_multipart_upload(self):
        self.s3.errors["list_parts"] = ClientError("NoSuchUpload")
        status, payload = self.call(RESUME)
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"]["code"], "UPLOAD_EXPIRED")

    def test_completion_uses_s3_etags_not_client_supplied_values(self):
        forged = {"parts": [{"partNumber": 1, "etag": '"forged-client-etag"'}]}
        status, payload = self.call(COMPLETE, body=forged)
        self.assertEqual(status, 202)
        self.assertEqual(payload["state"], "INSPECTION_QUEUED")
        self.assertEqual(self.s3.completed_parts, [[{
            "PartNumber": 1, "ETag": '"0123456789abcdef0123456789abcdef"'
        }]])
        self.assertEqual(self.table.items[KEY]["objectVersionId"], "version-1")
        self.assertFalse(hasattr(self.s3, "last_get_version"))
        self.assertEqual(len(self.queue.messages), 1)
        queued = json.loads(self.queue.messages[0]["MessageBody"])
        self.assertEqual(queued["ownerId"], "user-1")
        self.assertEqual(queued["sessionId"], self.table.items[KEY]["sessionId"])
        self.assertEqual(queued["assetId"], ASSET)
        self.assertEqual(queued["objectKey"], self.table.items[KEY]["objectKey"])
        self.assertEqual(queued["versionId"], "version-1")

    def test_queue_failure_keeps_persisted_version_and_retry_requeues_without_recompletion(self):
        self.queue.error = RuntimeError("temporary SQS failure")
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 503)
        self.assertEqual(payload["error"]["code"], "INSPECTION_ENQUEUE_FAILED")
        self.assertEqual(self.state(), "UPLOADED")
        self.assertEqual(self.table.items[KEY]["objectVersionId"], "version-1")
        self.assertEqual(len(self.s3.completed), 1)
        self.assertEqual(self.table.items[KEY]["GSI1PK"], "RECONCILE#ASSET")

        self.queue.error = None
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 202)
        self.assertEqual(payload["state"], "INSPECTION_QUEUED")
        self.assertEqual(len(self.s3.completed), 1)
        self.assertEqual(len(self.queue.messages), 1)
        self.assertNotIn("GSI1PK", self.table.items[KEY])
        self.assertNotIn("GSI1SK", self.table.items[KEY])

    def test_repeated_complete_does_not_requeue_already_dispatched_asset(self):
        self.assertEqual(self.call(COMPLETE)[0], 202)
        self.queue.messages.clear()
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 202)
        self.assertEqual(payload["state"], "INSPECTION_QUEUED")
        self.assertEqual(len(self.s3.completed), 1)
        self.assertEqual(self.queue.messages, [])

    def test_scheduled_reconciliation_retries_pending_inspection_dispatch(self):
        self.queue.error = RuntimeError("temporary SQS failure")
        self.assertEqual(self.call(COMPLETE)[0], 503)
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "PENDING")
        self.queue.error = None

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "QUEUED")
        self.assertEqual(len(self.queue.messages), 1)

    def test_scheduled_reconciliation_blocks_pending_dispatch_after_revocation(self):
        self.queue.error = RuntimeError("temporary SQS failure")
        self.assertEqual(self.call(COMPLETE)[0], 503)
        self.table.items[("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")] = {
            "pk": "USER#user-1",
            "sk": "REVOCATION#44444444-4444-4444-4444-444444444444",
            "entityType": "CONSENT_REVOCATION",
            "consentId": "44444444-4444-4444-4444-444444444444",
            "cleanupState": "REQUESTED",
        }
        self.queue.error = None

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(self.queue.messages, [])

    def test_completion_uses_version_returned_by_multipart_completion(self):
        self.s3.head_object = lambda **_: (_ for _ in ()).throw(AssertionError("HeadObject must not be called"))
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 202)
        self.assertEqual(payload["versionId"], "version-1")
        self.assertEqual(self.table.items[KEY]["objectVersionId"], "version-1")

    def test_completion_rejects_missing_s3_parts_without_completing(self):
        self.s3.parts = []
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"]["code"], "UPLOAD_PARTS_INCOMPLETE")

    def test_completion_rejects_part_total_that_differs_from_upload_intent(self):
        self.s3.parts[0]["Size"] = 2048
        status, payload = self.call(COMPLETE)
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "MEDIA_SIZE_MISMATCH")
        self.assertEqual(self.s3.completed, [])
        self.assertEqual(self.state(), "REJECTED_SIZE")

    def test_concurrent_cancellations_both_succeed(self):
        inner = []
        self.s3.on_abort = lambda: inner.append(self.call(CANCEL))  # second request runs while the first is aborting
        outer = self.call(CANCEL)
        self.assertEqual((inner[0][0], outer[0], self.state()), (200, 200, "CANCELED"))

    def test_cancel_wins_race_then_completion_is_rejected(self):
        self.assertEqual(self.call(CANCEL)[0], 200)
        self.assertEqual(self.call(COMPLETE)[0], 409)
        self.assertEqual(self.s3.completed, [])
        self.assertNotIn("GSI1PK", self.table.items[KEY])
        self.assertNotIn("GSI1SK", self.table.items[KEY])

    def test_completion_wins_race_then_cancel_is_rejected(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.assertEqual(self.call(CANCEL)[0], 409)
        self.assertEqual(self.s3.aborted, [])

    def test_retry_after_s3_abort_but_failed_database_write(self):
        self.table.fail_updates = [None, ClientError("ProvisionedThroughputExceededException")]
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual(self.state(), "CANCELING")
        self.assertEqual(self.call(CANCEL)[0], 200)
        self.assertEqual(self.state(), "CANCELED")

    def test_database_failure_before_abort_touches_nothing(self):
        self.table.fail_updates = [ClientError("InternalServerError")]
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual((self.state(), self.s3.aborted), ("UPLOAD_PENDING", []))

    def test_s3_abort_error_keeps_upload_retryable(self):
        self.s3.errors["abort"] = ClientError("InternalError")
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual(self.state(), "CANCELING")
        del self.s3.errors["abort"]
        self.assertEqual(self.call(CANCEL)[0], 200)

    def test_wrong_session_is_rejected_for_cancel_and_complete(self):
        self.assertEqual(self.call(CANCEL, session=OTHER_SESSION)[0], 404)
        self.assertEqual(self.call(COMPLETE, session=OTHER_SESSION)[0], 404)
        self.assertEqual(self.state(), "UPLOAD_PENDING")

    def test_stale_cancellation_without_object_aborts_and_marks_canceled(self):
        self.table.items[KEY]["state"] = "CANCELING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.object_exists = False
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CANCELED")
        self.assertEqual(self.s3.aborted, ["up-1"])

    def test_stale_cancellation_accepts_already_aborted_upload(self):
        self.table.items[KEY]["state"] = "CANCELING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.object_exists = False
        self.s3.aborted = ["up-1"]
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CANCELED")

    def test_stale_cancellation_deletes_unexpected_completed_object(self):
        self.table.items[KEY]["state"] = "CANCELING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CANCELED")
        self.assertEqual(self.s3.deleted, [(self.table.items[KEY]["objectKey"], "version-1")])

    def test_transient_cancellation_abort_error_leaves_item_for_retry(self):
        self.table.items[KEY]["state"] = "CANCELING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.object_exists = False
        self.s3.errors["abort"] = ClientError("InternalError")
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.state(), "CANCELING")

    def test_stale_completion_with_completed_object_is_recovered(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.complete_multipart_upload(Bucket=app.bucket, Key=self.table.items[KEY]["objectKey"], UploadId="up-1",
                                          MultipartUpload={"Parts": []})
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "UPLOADED")
        self.assertEqual(self.table.items[KEY]["actualSizeBytes"], 4096)
        self.assertEqual(self.table.items[KEY]["objectVersionId"], "version-1")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "PENDING")
        self.assertEqual(self.table.items[KEY]["GSI1PK"], "RECONCILE#ASSET")
        self.assertTrue(self.table.items[KEY]["GSI1SK"].endswith(f"#{ASSET}"))

        dispatch = app.reconcile_handler({}, None)
        self.assertEqual(dispatch["recovered"], 1)
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "QUEUED")
        self.assertNotIn("GSI1PK", self.table.items[KEY])
        self.assertNotIn("GSI1SK", self.table.items[KEY])
        self.assertEqual(len(self.queue.messages), 1)

    def test_inspection_dispatch_waits_for_exact_version_clean_scan_tag(self):
        self.table.items[KEY]["state"] = "UPLOADED"
        self.table.items[KEY]["inspectionDispatchState"] = "PENDING"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        self.s3.malware_scan_status = None

        result = app.dispatch_pending_inspection("user-1", SESSION, self.table.items[KEY])

        self.assertEqual(result, "SCAN_PENDING")
        self.assertEqual(self.queue.messages, [])
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "PENDING")
        self.assertEqual(self.s3.tagging_calls, [(self.table.items[KEY]["objectKey"], "version-1")])

    def test_inspection_dispatch_quarantines_threat_tag(self):
        self.table.items[KEY]["state"] = "UPLOADED"
        self.table.items[KEY]["inspectionDispatchState"] = "PENDING"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        self.s3.malware_scan_status = "THREATS_FOUND"

        result = app.dispatch_pending_inspection("user-1", SESSION, self.table.items[KEY])

        self.assertEqual(result, "QUARANTINED")
        self.assertEqual(self.state(), "QUARANTINED")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(self.table.items[KEY]["malwareScanStatus"], "THREAT")
        self.assertEqual(self.queue.messages, [])

    def test_inspection_dispatch_sends_unsupported_scan_result_to_manual_review(self):
        self.table.items[KEY]["state"] = "UPLOADED"
        self.table.items[KEY]["inspectionDispatchState"] = "PENDING"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        self.s3.malware_scan_status = "FAILED"

        result = app.dispatch_pending_inspection("user-1", SESSION, self.table.items[KEY])

        self.assertEqual(result, "MALWARE_SCAN_REVIEW")
        self.assertEqual(self.state(), "MALWARE_SCAN_REVIEW")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(self.table.items[KEY]["malwareScanStatus"], "MANUAL_REVIEW")
        self.assertEqual(self.queue.messages, [])

    def test_complete_reports_malware_scan_pending_without_queueing(self):
        self.s3.malware_scan_status = None

        status, body = self.call(COMPLETE)

        self.assertEqual(status, 202)
        self.assertEqual(body["state"], "MALWARE_SCAN_PENDING")
        self.assertEqual(self.state(), "UPLOADED")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "PENDING")
        self.assertEqual(self.table.items[KEY]["GSI1PK"], "RECONCILE#ASSET")
        self.assertEqual(self.queue.messages, [])

    def test_complete_quarantines_threat_tag_without_queueing(self):
        self.s3.malware_scan_status = "THREATS_FOUND"

        status, body = self.call(COMPLETE)

        self.assertEqual(status, 202)
        self.assertEqual(body["state"], "QUARANTINED")
        self.assertEqual(self.state(), "QUARANTINED")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "BLOCKED")
        self.assertNotIn("GSI1PK", self.table.items[KEY])
        self.assertEqual(self.queue.messages, [])

    def test_complete_sends_failed_scan_to_manual_review(self):
        self.s3.malware_scan_status = "FAILED"

        status, body = self.call(COMPLETE)

        self.assertEqual(status, 202)
        self.assertEqual(body["state"], "MALWARE_SCAN_REVIEW")
        self.assertEqual(self.state(), "MALWARE_SCAN_REVIEW")
        self.assertEqual(self.table.items[KEY]["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(self.queue.messages, [])

    def test_revocation_work_index_tracks_retry_and_clears_on_completion(self):
        revoke_event = event(REVOKE)
        revoke_event["pathParameters"] = {"consentId": CONSENT}

        response = app.handler(revoke_event, None)
        self.assertEqual(response["statusCode"], 200)
        revocation_key = ("USER#user-1", f"REVOCATION#{CONSENT}")
        revocation = self.table.items[revocation_key]
        self.assertEqual(revocation["GSI1PK"], "RECONCILE#REVOCATION")
        self.assertTrue(revocation["GSI1SK"].endswith(f"#user-1#{CONSENT}"))

        self.s3.errors["delete"] = ClientError("InternalError")
        first = app.reconcile_handler({}, None)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(self.table.items[revocation_key]["cleanupState"], "PROCESSING")
        self.assertEqual(self.table.items[revocation_key]["GSI1PK"], "RECONCILE#REVOCATION")

        self.s3.errors.pop("delete")
        second = app.reconcile_handler({}, None)
        self.assertEqual(second["recovered"], 1)
        self.assertEqual(self.table.items[revocation_key]["cleanupState"], "COMPLETE")
        self.assertNotIn("GSI1PK", self.table.items[revocation_key])
        self.assertNotIn("GSI1SK", self.table.items[revocation_key])

    def test_revocation_cleanup_deletes_exact_uploaded_object_version(self):
        self.table.items[KEY]["state"] = "MEDIA_QA_PASSED"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.table.items[KEY]["consentCleanupState"], "COMPLETE")
        self.assertEqual(self.table.items[("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")]["cleanupState"], "COMPLETE")
        self.assertEqual(self.s3.deleted, [(self.table.items[KEY]["objectKey"], "version-1")])

    def test_revocation_cleanup_aborts_multipart_upload_without_object(self):
        self.table.items[KEY]["state"] = "UPLOAD_PENDING"
        self.s3.object_exists = False
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.table.items[KEY]["consentCleanupState"], "COMPLETE")
        self.assertEqual(self.s3.aborted, ["up-1"])
        self.assertEqual(self.s3.deleted, [])

    def test_version_lookup_paginates_and_filters_prefix_collisions(self):
        key = self.table.items[KEY]["objectKey"]
        calls = []
        def listing(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                return {
                    "Versions": [{"Key": key + "-collision", "VersionId": "other", "Size": 9, "IsLatest": True}],
                    "DeleteMarkers": [], "IsTruncated": True,
                    "NextKeyMarker": key, "NextVersionIdMarker": "older-version",
                }
            return {
                "Versions": [{"Key": key, "VersionId": "exact-version", "Size": 4096, "IsLatest": True}],
                "DeleteMarkers": [], "IsTruncated": False,
            }
        self.s3.list_object_versions = listing

        result = app.find_current_object_version(key)

        self.assertEqual(result, {"versionId": "exact-version", "size": 4096})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["KeyMarker"], key)
        self.assertEqual(calls[1]["VersionIdMarker"], "older-version")

    def test_version_lookup_returns_none_for_latest_delete_marker(self):
        key = self.table.items[KEY]["objectKey"]
        self.s3.list_object_versions = lambda **_: {
            "Versions": [{"Key": key, "VersionId": "old-version", "Size": 4096, "IsLatest": False}],
            "DeleteMarkers": [{"Key": key, "VersionId": "delete-version", "IsLatest": True}],
            "IsTruncated": False,
        }
        self.assertIsNone(app.find_current_object_version(key))

    def test_version_lookup_fails_closed_when_listing_has_no_latest_marker(self):
        key = self.table.items[KEY]["objectKey"]
        self.s3.list_object_versions = lambda **_: {
            "Versions": [{"Key": key, "VersionId": "version-1", "Size": 4096}],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        with self.assertRaises(RuntimeError):
            app.find_current_object_version(key)

    def test_version_lookup_fails_closed_for_multiple_latest_versions(self):
        key = self.table.items[KEY]["objectKey"]
        self.s3.list_object_versions = lambda **_: {
            "Versions": [
                {"Key": key, "VersionId": "version-1", "Size": 4096, "IsLatest": True},
                {"Key": key, "VersionId": "version-2", "Size": 4096, "IsLatest": True},
            ],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        with self.assertRaises(RuntimeError):
            app.find_current_object_version(key)

    def test_version_lookup_fails_closed_for_null_version_id(self):
        key = self.table.items[KEY]["objectKey"]
        self.s3.list_object_versions = lambda **_: {
            "Versions": [{"Key": key, "VersionId": "null", "Size": 4096, "IsLatest": True}],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        with self.assertRaises(RuntimeError):
            app.find_current_object_version(key)

    def test_version_lookup_fails_closed_when_pagination_marker_stalls(self):
        key = self.table.items[KEY]["objectKey"]
        def listing(**_):
            return {
                "Versions": [], "DeleteMarkers": [], "IsTruncated": True,
                "NextKeyMarker": key, "NextVersionIdMarker": "same-marker",
            }
        self.s3.list_object_versions = listing
        with self.assertRaises(RuntimeError):
            app.find_current_object_version(key)

    def test_cleanup_helper_marks_unversioned_existing_object_for_manual_review(self):
        asset = self.table.items[KEY]
        asset["state"] = "MEDIA_QA_FAILED"
        self.s3.list_object_versions = lambda **kwargs: {
            "Versions": [{"Key": kwargs["Prefix"], "Size": 4096, "IsLatest": True}],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        session = self.table.items[("USER#user-1", f"SESSION#{SESSION}")]

        result = app.cleanup_revoked_asset(asset, session)

        self.assertEqual(result, "MANUAL_REVIEW")
        self.assertEqual(asset["consentCleanupState"], "MANUAL_REVIEW")
        self.assertEqual(asset["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(self.s3.deleted, [])

    def test_revocation_cleanup_marks_unversioned_existing_object_for_manual_review(self):
        self.table.items[KEY]["state"] = "MEDIA_QA_FAILED"
        self.s3.list_object_versions = lambda **kwargs: {
            "Versions": [{"Key": kwargs["Prefix"], "Size": 4096, "IsLatest": True}],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.table.items[KEY]["consentCleanupState"], "MANUAL_REVIEW")
        self.assertEqual(self.table.items[("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")]["cleanupState"], "MANUAL_REVIEW")
        self.assertEqual(self.s3.deleted, [])

    def test_revocation_cleanup_does_not_claim_complete_when_session_is_missing(self):
        self.table.items[KEY]["state"] = "MEDIA_QA_PASSED"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        self.table.items.pop(("USER#user-1", f"SESSION#{SESSION}"))
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {
            "pk": revocation_key[0], "sk": revocation_key[1],
            "entityType": "CONSENT_REVOCATION",
            "consentId": "44444444-4444-4444-4444-444444444444",
            "cleanupState": "REQUESTED",
        }

        result = app.reconcile_handler({}, None)

        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.table.items[revocation_key]["cleanupState"], "MANUAL_REVIEW")
        self.assertEqual(self.s3.deleted, [])

    def test_consent_cleanup_deletes_all_exact_versions_and_delete_markers(self):
        key = self.table.items[KEY]["objectKey"]
        entries = [
            {"Key": key, "VersionId": "version-2", "Size": 4096, "IsLatest": True},
            {"Key": key + "-collision", "VersionId": "collision", "Size": 1, "IsLatest": True},
            {"Key": key, "VersionId": "version-1", "Size": 4096, "IsLatest": False},
            {"Key": key, "VersionId": "delete-marker-1", "IsLatest": False},
        ]

        def listing(**kwargs):
            marker = kwargs.get("VersionIdMarker")
            if marker is None:
                page_entries = entries[:2]
                next_marker = "older"
            else:
                page_entries = entries[2:]
                next_marker = None
            page_entries = [
                item for item in page_entries
                if (item["Key"], item["VersionId"]) not in self.s3.deleted
            ]
            versions = [item for item in page_entries if item["VersionId"] != "delete-marker-1"]
            markers = [item for item in page_entries if item["VersionId"] == "delete-marker-1"]
            return {
                "Versions": versions,
                "DeleteMarkers": markers,
                "IsTruncated": next_marker is not None,
                **({"NextKeyMarker": key, "NextVersionIdMarker": next_marker} if next_marker else {}),
            }

        self.s3.list_object_versions = listing
        deleted = app.delete_all_exact_object_versions(key)

        self.assertEqual(deleted, 3)
        self.assertEqual(
            sorted(version for _, version in self.s3.deleted),
            ["delete-marker-1", "version-1", "version-2"],
        )

    def test_transient_delete_error_is_not_converted_to_manual_review_success(self):
        asset = self.table.items[KEY]
        asset["state"] = "MEDIA_QA_PASSED"
        asset["objectVersionId"] = "version-1"
        session = self.table.items[("USER#user-1", f"SESSION#{SESSION}")]
        self.s3.errors["delete"] = ClientError("InternalError")

        with self.assertRaises(ClientError):
            app.cleanup_revoked_asset(asset, session)

        self.assertNotEqual(asset.get("consentCleanupState"), "COMPLETE")
        self.assertEqual(self.s3.deleted, [])

    def test_revocation_cleanup_retries_s3_delete_failure(self):
        self.table.items[KEY]["state"] = "MEDIA_QA_PASSED"
        self.table.items[KEY]["objectVersionId"] = "version-1"
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}
        self.s3.errors["delete"] = ClientError("InternalError")

        first = app.reconcile_handler({}, None)
        self.assertEqual(first["failed"], 1)
        self.assertEqual(self.state(), "MEDIA_QA_PASSED")
        self.assertNotIn("consentCleanupState", self.table.items[KEY])
        self.assertEqual(self.table.items[revocation_key]["cleanupState"], "PROCESSING")

        self.s3.errors.pop("delete")
        second = app.reconcile_handler({}, None)
        self.assertEqual(second["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.table.items[KEY]["consentCleanupState"], "COMPLETE")
        self.assertEqual(self.table.items[revocation_key]["cleanupState"], "COMPLETE")
        self.assertEqual(len(self.s3.deleted), 1)

    def test_stale_completion_without_object_is_aborted_and_failed(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.object_exists = False
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "FAILED_COMPLETION")
        self.assertEqual(self.s3.aborted, ["up-1"])

    def test_revoked_consent_deletes_completed_object_during_recovery(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        revocation_key = ("USER#user-1", "REVOCATION#44444444-4444-4444-4444-444444444444")
        self.table.items[revocation_key] = {"pk": revocation_key[0], "sk": revocation_key[1], "entityType": "CONSENT_REVOCATION", "consentId": "44444444-4444-4444-4444-444444444444", "cleanupState": "REQUESTED"}
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "CONSENT_REVOKED")
        self.assertEqual(self.s3.deleted, [(self.table.items[KEY]["objectKey"], "version-1")])

    def test_transient_s3_version_listing_error_leaves_completion_for_retry(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.errors["list_versions"] = ClientError("InternalError")
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.state(), "COMPLETING")

    def test_recent_completion_is_not_touched(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = app.now()
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["examined"], 0)
        self.assertEqual(self.state(), "COMPLETING")

    def test_stale_completion_with_invalid_object_is_rejected(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.table.items[KEY]["updatedAt"] = "2020-01-01T00:00:00+00:00"
        self.s3.list_object_versions = lambda **kwargs: {
            "Versions": [{"Key": kwargs["Prefix"], "VersionId": "version-1", "Size": 12, "IsLatest": True}],
            "DeleteMarkers": [], "IsTruncated": False,
        }
        result = app.reconcile_handler({}, None)
        self.assertEqual(result["recovered"], 1)
        self.assertEqual(self.state(), "REJECTED_SIZE")


if __name__ == "__main__":
    unittest.main()
