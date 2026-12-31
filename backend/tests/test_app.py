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


class UploadedObjectValidationTests(unittest.TestCase):
    def setUp(self):
        self.asset = {"expectedSizeBytes": 4096, "contentType": "audio/webm;codecs=opus"}

    def head(self, **overrides):
        value = {
            "ContentLength": 4096,
            "ContentType": "audio/webm",
            "Metadata": {"session-id": "session-1", "asset-id": "asset-1"},
        }
        value.update(overrides)
        return value

    def test_accepts_matching_size_type_and_object_metadata(self):
        self.assertIsNone(app.validate_uploaded_object(
            self.head(), self.asset, "session-1", "asset-1"
        ))

    def test_rejects_size_mismatch(self):
        self.assertEqual(app.validate_uploaded_object(
            self.head(ContentLength=4095), self.asset, "session-1", "asset-1"
        ), "MEDIA_SIZE_MISMATCH")

    def test_rejects_content_type_mismatch(self):
        self.assertEqual(app.validate_uploaded_object(
            self.head(ContentType="audio/mpeg"), self.asset, "session-1", "asset-1"
        ), "MEDIA_METADATA_MISMATCH")

    def test_rejects_object_metadata_mismatch(self):
        self.assertEqual(app.validate_uploaded_object(
            self.head(Metadata={"session-id": "other", "asset-id": "asset-1"}),
            self.asset, "session-1", "asset-1"
        ), "MEDIA_METADATA_MISMATCH")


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


class ConsentEndpointTests(unittest.TestCase):
    def event(self, route, body, path_parameters=None, method="POST"):
        return {
            "routeKey": route,
            "pathParameters": path_parameters or {},
            "requestContext": {
                "http": {"method": method},
                "authorizer": {"jwt": {"claims": {"sub": "test-user"}}},
            },
            "body": json.dumps(body),
        }

    def test_create_consent_record_persists_user_scoped_versioned_record(self):
        from unittest.mock import patch
        with patch.object(app.table, "put_item") as put_item:
            result = app.handler(self.event(
                "POST /consent-records",
                {
                    "speakerType": "own_voice",
                    "termsVersion": "voice-consent-1",
                    "purposes": ["recording_capture"],
                    "authorizationConfirmed": True,
                },
            ), None)
        self.assertEqual(result["statusCode"], 201)
        payload = json.loads(result["body"])
        self.assertEqual(payload["state"], "ACTIVE")
        self.assertEqual(payload["schemaVersion"], 1)
        item = put_item.call_args.kwargs["Item"]
        self.assertEqual(item["pk"], "USER#test-user")
        self.assertEqual(item["purposes"], ["recording_capture"])

    def test_revoke_foreign_users_consent_is_not_found(self):
        from unittest.mock import patch
        import uuid
        consent_id = str(uuid.uuid4())
        with patch.object(app.table, "get_item", return_value={}) as get_item, \
             patch.object(app.table, "put_item") as put_item:
            result = app.handler(self.event(
                "POST /consent-records/{consentId}/revoke",
                {},
                {"consentId": consent_id},
            ), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "CONSENT_NOT_FOUND")
        self.assertEqual(get_item.call_args.kwargs["Key"], {
            "pk": "USER#test-user", "sk": f"CONSENT#{consent_id}"
        })
        put_item.assert_not_called()

    def test_concurrent_duplicate_revocation_returns_existing_revocation(self):
        from unittest.mock import patch
        from botocore.exceptions import ClientError
        import uuid
        consent_id = str(uuid.uuid4())
        existing = {
            "consentId": consent_id,
            "revokedAt": "2026-12-30T12:00:00+00:00",
            "cleanupState": "REQUESTED",
        }
        conditional_failure = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException", "Message": "already exists"}},
            "PutItem",
        )
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": {"consentId": consent_id}},
            {},
            {"Item": existing},
        ]) as get_item, patch.object(app.table, "put_item", side_effect=conditional_failure):
            result = app.handler(self.event(
                "POST /consent-records/{consentId}/revoke",
                {},
                {"consentId": consent_id},
            ), None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"]), {
            "consentId": consent_id,
            "state": "REVOKED",
            "revokedAt": existing["revokedAt"],
            "cleanupState": "REQUESTED",
        })
        self.assertEqual(get_item.call_count, 3)

    def test_session_creation_cannot_use_another_users_consent(self):
        from unittest.mock import patch
        import uuid
        consent_id = str(uuid.uuid4())
        with patch.object(app.table, "get_item", return_value={}) as get_item, \
             patch.object(app.table, "put_item") as put_item:
            result = app.handler(self.event(
                "POST /recording-sessions",
                {
                    "consentId": consent_id,
                    "speakerType": "own_voice",
                    "authorizationConfirmed": True,
                },
            ), None)
        self.assertEqual(result["statusCode"], 403)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "CONSENT_NOT_VALID")
        queried_keys = [call.kwargs["Key"] for call in get_item.call_args_list]
        self.assertEqual(queried_keys, [
            {"pk": "USER#test-user", "sk": f"CONSENT#{consent_id}"},
            {"pk": "USER#test-user", "sk": f"REVOCATION#{consent_id}"},
        ])
        put_item.assert_not_called()

    def test_session_qa_does_not_query_assets_for_another_users_session(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        with patch.object(app.table, "get_item", return_value={}) as get_item, \
             patch.object(app.table, "query") as query:
            result = app.handler(self.event(
                "GET /recording-sessions/{sessionId}/qa",
                {},
                {"sessionId": session_id},
                method="GET",
            ), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "SESSION_NOT_FOUND")
        self.assertEqual(get_item.call_args.kwargs["Key"], {
            "pk": "USER#test-user", "sk": f"SESSION#{session_id}"
        })
        query.assert_not_called()

    def test_session_creation_rejects_missing_consent_record(self):
        from unittest.mock import patch
        import uuid
        consent_id = str(uuid.uuid4())
        with patch.object(app.table, "get_item", return_value={}):
            result = app.handler(self.event(
                "POST /recording-sessions",
                {
                    "consentId": consent_id,
                    "speakerType": "own_voice",
                    "authorizationConfirmed": True,
                },
            ), None)
        self.assertEqual(result["statusCode"], 403)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "CONSENT_NOT_VALID")

    def test_session_creation_rejects_revoked_consent(self):
        from unittest.mock import patch
        import uuid
        consent_id = str(uuid.uuid4())
        consent = {"state": "ACTIVE", "speakerType": "own_voice", "purposes": ["recording_capture"]}
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": consent},
            {"Item": {"revokedAt": "2026-12-28T00:00:00+00:00"}},
        ]):
            result = app.handler(self.event(
                "POST /recording-sessions",
                {
                    "consentId": consent_id,
                    "speakerType": "own_voice",
                    "authorizationConfirmed": True,
                },
            ), None)
        self.assertEqual(result["statusCode"], 403)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "CONSENT_REVOKED")

    def test_upload_intent_rejects_revoked_consent(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        session = {"consentId": str(uuid.uuid4())}
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": session},
            {"Item": {"revokedAt": "2026-12-28T00:00:00+00:00"}},
        ]), patch.object(app.s3, "create_multipart_upload") as create_upload:
            result = app.handler({
                "routeKey": "POST /recording-sessions/{sessionId}/assets",
                "pathParameters": {"sessionId": session_id},
                "requestContext": {
                    "http": {"method": "POST"},
                    "authorizer": {"jwt": {"claims": {"sub": "test-user"}}},
                },
                "body": json.dumps({
                    "contentType": "audio/webm",
                    "expectedSizeBytes": 1024,
                    "segmentId": "segment-01",
                }),
            }, None)
        self.assertEqual(result["statusCode"], 403)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "CONSENT_REVOKED")
        create_upload.assert_not_called()

    def test_session_qa_keeps_uploaded_media_pending_until_technical_and_acoustic_qa_pass(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        asset = {
            "assetId": "asset-uploaded",
            "sessionId": session_id,
            "segmentId": "segment-01",
            "state": "UPLOADED",
            "createdAt": "2026-12-30T12:00:00+00:00",
        }
        with patch.object(app.table, "get_item", return_value={"Item": {"state": "CREATED"}}), \
             patch.object(app.table, "query", return_value={"Items": [asset]}):
            result = app.handler(self.event(
                "GET /recording-sessions/{sessionId}/qa",
                {},
                {"sessionId": session_id},
                method="GET",
            ), None)
        payload = json.loads(result["body"])
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(payload["completedSegmentCount"], 0)
        self.assertEqual(payload["coveragePercent"], 0)
        self.assertEqual(payload["pendingSegmentIds"], ["segment-01"])
        self.assertEqual(payload["segments"][0]["state"], "PENDING")

    def test_session_qa_counts_media_qa_passed_as_completed_segment(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        asset = {
            "assetId": "asset-passed",
            "sessionId": session_id,
            "segmentId": "segment-01",
            "state": "MEDIA_QA_PASSED",
            "createdAt": "2026-12-30T12:00:00+00:00",
        }
        with patch.object(app.table, "get_item", return_value={"Item": {"state": "CREATED"}}), \
             patch.object(app.table, "query", return_value={"Items": [asset]}):
            result = app.handler(self.event(
                "GET /recording-sessions/{sessionId}/qa",
                {},
                {"sessionId": session_id},
                method="GET",
            ), None)
        payload = json.loads(result["body"])
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(payload["completedSegmentCount"], 1)
        self.assertEqual(payload["coveragePercent"], 25)
        self.assertEqual(payload["segments"][0], {
            "segmentId": "segment-01", "state": "UPLOADED", "assetId": "asset-passed"
        })

    def test_session_qa_marks_failed_or_blocked_media_for_retake(self):
        from unittest.mock import patch
        import uuid
        for asset_state in ("MEDIA_QA_FAILED", "QUARANTINED", "MALWARE_SCAN_REVIEW", "CONSENT_REVOKED"):
            with self.subTest(asset_state=asset_state):
                session_id = str(uuid.uuid4())
                asset = {
                    "assetId": f"asset-{asset_state.lower()}",
                    "sessionId": session_id,
                    "segmentId": "segment-01",
                    "state": asset_state,
                    "createdAt": "2026-12-30T12:00:00+00:00",
                }
                with patch.object(app.table, "get_item", return_value={"Item": {"state": "CREATED"}}), \
                     patch.object(app.table, "query", return_value={"Items": [asset]}):
                    result = app.handler(self.event(
                        "GET /recording-sessions/{sessionId}/qa",
                        {},
                        {"sessionId": session_id},
                        method="GET",
                    ), None)
                payload = json.loads(result["body"])
                self.assertEqual(result["statusCode"], 200)
                self.assertEqual(payload["status"], "RETAKE_REQUIRED")
                self.assertEqual(payload["retakeSegmentIds"], ["segment-01"])
                self.assertEqual(payload["segments"][0]["state"], "RETAKE_REQUIRED")

    def test_session_status_returns_only_safe_asset_metadata(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        session = {
            "state": "CREATED",
            "speakerType": "own_voice",
            "createdAt": "2026-12-28T00:00:00+00:00",
            "consentId": "private-consent-reference",
        }
        asset = {
            "assetId": "asset-1",
            "sessionId": session_id,
            "segmentId": "segment-01",
            "state": "UPLOADED",
            "contentType": "audio/webm",
            "expectedSizeBytes": 4096,
            "actualSizeBytes": 4096,
            "createdAt": "2026-12-28T00:01:00+00:00",
            "objectKey": "raw/private/object-key",
            "uploadId": "private-upload-id",
            "expiresIn": 123456,
        }
        with patch.object(app.table, "get_item", return_value={"Item": session}), \
             patch.object(app.table, "query", return_value={"Items": [asset]}) as query:
            result = app.handler(self.event(
                "GET /recording-sessions/{sessionId}", {},
                {"sessionId": session_id},
                method="GET",
            ), None)
        self.assertEqual(result["statusCode"], 200)
        payload = json.loads(result["body"])
        self.assertEqual(payload["sessionId"], session_id)
        self.assertEqual(payload["assets"][0]["assetId"], "asset-1")
        self.assertEqual(payload["assets"][0]["actualSizeBytes"], 4096)
        self.assertNotIn("objectKey", payload["assets"][0])
        self.assertNotIn("uploadId", payload["assets"][0])
        self.assertNotIn("consentId", payload)
        query.assert_called_once()

    def test_session_status_does_not_query_assets_for_unknown_session(self):
        from unittest.mock import patch
        import uuid
        with patch.object(app.table, "get_item", return_value={}), \
             patch.object(app.table, "query") as query:
            result = app.handler(self.event(
                "GET /recording-sessions/{sessionId}", {},
                {"sessionId": str(uuid.uuid4())},
                method="GET",
            ), None)
        self.assertEqual(result["statusCode"], 404)
        query.assert_not_called()

    def test_completed_asset_is_not_aborted_again_after_consent_revocation(self):
        from unittest.mock import patch
        import uuid
        session_id = str(uuid.uuid4())
        asset_id = str(uuid.uuid4())
        session = {"consentId": str(uuid.uuid4())}
        asset = {
            "sessionId": session_id,
            "state": "UPLOADED",
            "assetId": asset_id,
            "objectKey": app.build_asset_object_key("test-user", session_id, asset_id),
            "uploadId": "already-completed-upload",
            "partCount": 1,
        }
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": session},
            {"Item": asset},
        ]), patch.object(app.s3, "abort_multipart_upload") as abort_upload:
            result = app.handler(self.event(
                "POST /recording-sessions/{sessionId}/assets/{assetId}/complete",
                {"parts": [{"partNumber": 1, "etag": '"0123456789abcdef0123456789abcdef"'}]},
                {"sessionId": session_id, "assetId": asset_id},
            ), None)
        self.assertEqual(result["statusCode"], 409)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "UPLOAD_NOT_PENDING")
        abort_upload.assert_not_called()


class UploadCancellationTests(unittest.TestCase):
    def event(self, session_id, asset_id):
        return {
            "routeKey": "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel",
            "pathParameters": {"sessionId": session_id, "assetId": asset_id},
            "requestContext": {
                "http": {"method": "POST"},
                "authorizer": {"jwt": {"claims": {"sub": "test-user"}}},
            },
            "body": "{}",
        }

    def test_pending_upload_is_aborted_and_marked_canceled(self):
        from unittest.mock import patch
        import uuid
        session_id, asset_id = str(uuid.uuid4()), str(uuid.uuid4())
        session = {"consentId": str(uuid.uuid4())}
        asset = {
            "sessionId": session_id, "state": "UPLOAD_PENDING",
            "assetId": asset_id,
            "objectKey": app.build_asset_object_key("test-user", session_id, asset_id), "uploadId": "private-upload-id",
        }
        with patch.object(app.table, "get_item", side_effect=[{"Item": session}, {"Item": asset}]), \
             patch.object(app.table, "update_item") as update, \
             patch.object(app.s3, "abort_multipart_upload") as abort:
            result = app.handler(self.event(session_id, asset_id), None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"]), {"assetId": asset_id, "state": "CANCELED"})
        abort.assert_called_once_with(Bucket=app.bucket, Key=app.build_asset_object_key("test-user", session_id, asset_id), UploadId=asset["uploadId"])
        self.assertEqual(update.call_count, 2)
        self.assertEqual(update.call_args_list[0].kwargs["ExpressionAttributeValues"][":canceling"], "CANCELING")
        self.assertEqual(update.call_args_list[1].kwargs["ExpressionAttributeValues"][":canceled"], "CANCELED")

    def test_repeated_cancellation_is_idempotent(self):
        from unittest.mock import patch
        import uuid
        session_id, asset_id = str(uuid.uuid4()), str(uuid.uuid4())
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": {"consentId": "consent"}},
            {"Item": {"sessionId": session_id, "state": "CANCELED"}},
        ]), patch.object(app.table, "update_item") as update, \
             patch.object(app.s3, "abort_multipart_upload") as abort:
            result = app.handler(self.event(session_id, asset_id), None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"])["state"], "CANCELED")
        update.assert_not_called()
        abort.assert_not_called()

    def test_completed_asset_cannot_be_canceled(self):
        from unittest.mock import patch
        import uuid
        session_id, asset_id = str(uuid.uuid4()), str(uuid.uuid4())
        with patch.object(app.table, "get_item", side_effect=[
            {"Item": {"consentId": "consent"}},
            {"Item": {"sessionId": session_id, "state": "UPLOADED"}},
        ]), patch.object(app.table, "update_item") as update, \
             patch.object(app.s3, "abort_multipart_upload") as abort:
            result = app.handler(self.event(session_id, asset_id), None)
        self.assertEqual(result["statusCode"], 409)
        self.assertEqual(json.loads(result["body"])["error"]["code"], "UPLOAD_NOT_PENDING")
        update.assert_not_called()
        abort.assert_not_called()

    def test_cancellation_does_not_access_another_users_asset(self):
        from unittest.mock import patch
        import uuid
        session_id, asset_id = str(uuid.uuid4()), str(uuid.uuid4())
        with patch.object(app.table, "get_item", return_value={}) as get_item, \
             patch.object(app.s3, "abort_multipart_upload") as abort:
            result = app.handler(self.event(session_id, asset_id), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(get_item.call_count, 2)
        abort.assert_not_called()


if __name__ == "__main__":
    unittest.main()
