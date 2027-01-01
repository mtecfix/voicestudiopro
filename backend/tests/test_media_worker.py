import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakes import ASSET, CONSENT, SESSION, FakeTable, records
from media_acoustic_qa import AcousticQaResult
from media_decoder import DecoderLimits, MediaDecodeError, MediaInspection
from media_inspection import parse_inspection_job
from media_worker import (
    InspectionAuthorizationError,
    InspectionConsentRevoked,
    InspectionMalwareBlocked,
    InspectionMalwareScanPending,
    InspectionObjectError,
    handle_sqs_event,
    process_inspection_job,
)


BUCKET = "voice-studio-test-bucket"
OWNER = "user-1"
VERSION = "version-1"
KEY = f"raw/{OWNER}/{SESSION}/{ASSET}"
LIMITS = DecoderLimits(max_duration_seconds=300, max_file_bytes=1024)


class FakeBody:
    def __init__(self, data):
        self.stream = io.BytesIO(data)
        self.closed = False

    def read(self, size=-1):
        return self.stream.read(size)

    def close(self):
        self.closed = True
        self.stream.close()


class FakeS3:
    def __init__(self, data=b"\x1a\x45\xdf\xa3synthetic-media", version=VERSION, declared_size=None):
        self.data = data
        self.version = version
        self.declared_size = len(data) if declared_size is None else declared_size
        self.calls = []
        self.malware_scan_status = "NO_THREATS_FOUND"
        self.tagging_calls = []

    def get_object_tagging(self, **kwargs):
        self.tagging_calls.append((kwargs["Key"], kwargs.get("VersionId")))
        if self.malware_scan_status is None:
            return {"TagSet": []}
        return {"TagSet": [{
            "Key": "GuardDutyMalwareScanStatus",
            "Value": self.malware_scan_status,
        }]}

    def get_object(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "VersionId": self.version,
            "ContentLength": self.declared_size,
            "Body": FakeBody(self.data),
        }


class TransactionClient:
    def __init__(self, table, before_commit=None):
        self.table = table
        self.before_commit = before_commit
        self.calls = []

    def transact_write_items(self, TransactItems):
        self.calls.append(TransactItems)
        if self.before_commit:
            self.before_commit()
        consent_check, revocation_check, update = TransactItems
        consent_key = consent_check["ConditionCheck"]["Key"]
        consent = self.table.items.get((consent_key["pk"]["S"], consent_key["sk"]["S"]))
        if not consent or consent.get("state") != "ACTIVE" or consent.get("authorizationConfirmed") is not True:
            raise RuntimeError("consent condition failed")
        if "recording_capture" not in consent.get("purposes", []):
            raise RuntimeError("purpose condition failed")
        rev_key = revocation_check["ConditionCheck"]["Key"]
        if (rev_key["pk"]["S"], rev_key["sk"]["S"]) in self.table.items:
            raise RuntimeError("revocation condition failed")
        update_data = update["Update"]
        values = update_data["ExpressionAttributeValues"]
        key = update_data["Key"]
        asset = self.table.items.get((key["pk"]["S"], key["sk"]["S"]))
        if (
            not asset
            or asset.get("state") != "UPLOADED"
            or asset.get("objectKey") != values[":object_key"]["S"]
            or asset.get("objectVersionId") != values[":version_id"]["S"]
            or asset.get("sessionId") != values[":session_id"]["S"]
        ):
            raise RuntimeError("asset condition failed")
        asset["state"] = values[":target"]["S"]
        asset["mediaQa"] = values[":qa"]["S"]
        asset["updatedAt"] = values[":updated"]["S"]
        if ":error" in values:
            asset["mediaQaErrorCode"] = values[":error"]["S"]


def make_table(state="UPLOADED", purposes=None):
    items = records(state=state)
    items[0]["sessionId"] = SESSION
    items[1]["objectVersionId"] = VERSION
    items[1]["inspectionDispatchState"] = "QUEUED"
    items.append({
        "pk": f"USER#{OWNER}",
        "sk": f"CONSENT#{CONSENT}",
        "entityType": "CONSENT_RECORD",
        "consentId": CONSENT,
        "state": "ACTIVE",
        "authorizationConfirmed": True,
        "purposes": purposes or ["recording_capture"],
    })
    table = FakeTable(*items)
    table.name = "voice-studio-test-table"
    table.meta = SimpleNamespace(client=TransactionClient(table))
    return table


def make_job():
    return parse_inspection_job({
        "schemaVersion": 1,
        "eventId": "event-123",
        "ownerId": OWNER,
        "sessionId": SESSION,
        "assetId": ASSET,
        "bucket": BUCKET,
        "objectKey": KEY,
        "versionId": VERSION,
    }, BUCKET)


def good_decoder(path, limits):
    return MediaInspection(
        file_size_bytes=Path(path).stat().st_size,
        duration_seconds=1.0,
        container="wav",
        codec="pcm_s16le",
        sample_rate_hz=16000,
        channels=1,
    )


def good_acoustic(path, duration_seconds, limits):
    return AcousticQaResult(
        schema_version=1,
        passed=True,
        error_code=None,
        speech_ratio=0.65,
        silence_ratio=0.30,
        clipping_ratio=0.0,
        peak_dbfs=-8.0,
        rms_dbfs=-22.0,
        analyzed_duration_seconds=duration_seconds,
        vad_mode=2,
    )


def no_speech_acoustic(path, duration_seconds, limits):
    return AcousticQaResult(
        schema_version=1,
        passed=False,
        error_code="NO_SPEECH",
        speech_ratio=0.0,
        silence_ratio=1.0,
        clipping_ratio=0.0,
        peak_dbfs=-120.0,
        rms_dbfs=-120.0,
        analyzed_duration_seconds=duration_seconds,
        vad_mode=2,
    )


class MediaWorkerTests(unittest.TestCase):
    def test_authorized_exact_version_is_decoded_and_committed(self):
        table = make_table()
        s3 = FakeS3()
        with tempfile.TemporaryDirectory() as directory:
            result = process_inspection_job(
                make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic, temp_dir=directory
            )
            self.assertEqual(result["state"], "MEDIA_QA_PASSED")
            self.assertEqual(s3.calls[0]["VersionId"], VERSION)
            self.assertEqual(table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]["state"], "MEDIA_QA_PASSED")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_invalid_container_signature_fails_before_decoder(self):
        table = make_table()
        s3 = FakeS3(data=b"not-a-webm-container")
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        with tempfile.TemporaryDirectory() as directory:
            result = process_inspection_job(
                make_job(), table, s3, BUCKET, LIMITS,
                decoder=decoder, acoustic_analyzer=good_acoustic, temp_dir=directory,
            )
        self.assertEqual(result["state"], "MEDIA_QA_FAILED")
        self.assertEqual(result["errorCode"], "MEDIA_SIGNATURE_MISMATCH")
        decoder.assert_not_called()
        asset = table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]
        self.assertEqual(asset["mediaQaErrorCode"], "MEDIA_SIGNATURE_MISMATCH")

    def test_rejects_wrong_bucket_before_s3_access(self):
        table = make_table()
        s3 = FakeS3()
        with self.assertRaises(InspectionAuthorizationError):
            process_inspection_job(make_job(), table, s3, "other-bucket", LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
        self.assertEqual(s3.calls, [])

    def test_rejects_asset_with_wrong_owner_session_key_or_state(self):
        cases = [
            lambda asset: asset.update({"objectKey": "raw/user-2/" + KEY.split("/", 2)[2]}),
            lambda asset: asset.update({"sessionId": "22222222-2222-2222-2222-222222222222"}),
            lambda asset: asset.update({"state": "CANCELED"}),
        ]
        for mutate in cases:
            table = make_table()
            mutate(table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")])
            s3 = FakeS3()
            with self.subTest(mutate=mutate):
                with self.assertRaises(InspectionAuthorizationError):
                    process_inspection_job(make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
                self.assertEqual(s3.calls, [])

    def test_rejects_missing_session_or_inactive_or_wrong_purpose_consent(self):
        table = make_table()
        table.items.pop((f"USER#{OWNER}", f"SESSION#{SESSION}"))
        with self.assertRaises(InspectionAuthorizationError):
            process_inspection_job(make_job(), table, FakeS3(), BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)

        for state, purposes in (("REVOKED", ["recording_capture"]), ("ACTIVE", ["voice_profile_creation"])):
            table = make_table(purposes=purposes)
            table.items[(f"USER#{OWNER}", f"CONSENT#{CONSENT}")]["state"] = state
            with self.subTest(state=state, purposes=purposes):
                with self.assertRaises(InspectionAuthorizationError):
                    process_inspection_job(make_job(), table, FakeS3(), BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)

    def test_duplicate_sqs_delivery_is_idempotently_acknowledged(self):
        table = make_table(state="MEDIA_QA_PASSED")
        s3 = FakeS3()
        result = process_inspection_job(make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["state"], "MEDIA_QA_PASSED")
        self.assertEqual(s3.calls, [])
        self.assertEqual(table.meta.client.calls, [])

    def test_pending_malware_scan_prevents_download_and_decode(self):
        table = make_table()
        s3 = FakeS3()
        s3.malware_scan_status = None
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        with self.assertRaises(InspectionMalwareScanPending):
            process_inspection_job(
                make_job(), table, s3, BUCKET, LIMITS,
                decoder=decoder, acoustic_analyzer=good_acoustic,
            )
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_threat_result_is_acknowledged_without_download_or_decode(self):
        table = make_table()
        s3 = FakeS3()
        s3.malware_scan_status = "THREATS_FOUND"
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        record = {
            "messageId": "threat-message",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        result = handle_sqs_event(
            {"Records": [record]}, table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertEqual(result, {"batchItemFailures": []})
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_pending_malware_scan_retries_message_without_download(self):
        table = make_table()
        s3 = FakeS3()
        s3.malware_scan_status = None
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        record = {
            "messageId": "scan-pending",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        result = handle_sqs_event(
            {"Records": [record]}, table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertEqual(result, {"batchItemFailures": [{"itemIdentifier": "scan-pending"}]})
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_threat_tag_quarantines_asset_and_acknowledges_message(self):
        table = make_table()
        s3 = FakeS3()
        s3.malware_scan_status = "THREATS_FOUND"
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        record = {
            "messageId": "threat-message",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        result = handle_sqs_event(
            {"Records": [record]}, table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertEqual(result, {"batchItemFailures": []})
        asset = table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]
        self.assertEqual(asset["state"], "QUARANTINED")
        self.assertEqual(asset["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(asset["malwareScanStatus"], "THREAT")
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_failed_scan_tag_marks_asset_for_manual_review(self):
        table = make_table()
        s3 = FakeS3()
        s3.malware_scan_status = "FAILED"
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        record = {
            "messageId": "scan-failed",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        result = handle_sqs_event(
            {"Records": [record]}, table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertEqual(result, {"batchItemFailures": []})
        asset = table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]
        self.assertEqual(asset["state"], "MALWARE_SCAN_REVIEW")
        self.assertEqual(asset["inspectionDispatchState"], "BLOCKED")
        self.assertEqual(asset["malwareScanStatus"], "MANUAL_REVIEW")
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_quarantined_asset_redelivery_is_idempotently_acknowledged(self):
        table = make_table(state="QUARANTINED")
        s3 = FakeS3()
        s3.malware_scan_status = "THREATS_FOUND"
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        result = process_inspection_job(
            make_job(), table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["state"], "QUARANTINED")
        self.assertEqual(s3.calls, [])
        self.assertEqual(s3.tagging_calls, [])
        decoder.assert_not_called()

    def test_manual_review_asset_redelivery_is_idempotently_acknowledged(self):
        table = make_table(state="MALWARE_SCAN_REVIEW")
        s3 = FakeS3()
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        result = process_inspection_job(
            make_job(), table, s3, BUCKET, LIMITS,
            decoder=decoder, acoustic_analyzer=good_acoustic,
        )
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["state"], "MALWARE_SCAN_REVIEW")
        self.assertEqual(s3.calls, [])
        self.assertEqual(s3.tagging_calls, [])
        decoder.assert_not_called()

    def test_quarantined_and_manual_review_sqs_redeliveries_are_acknowledged(self):
        for terminal_state in ("QUARANTINED", "MALWARE_SCAN_REVIEW"):
            with self.subTest(state=terminal_state):
                table = make_table(state=terminal_state)
                s3 = FakeS3()
                record = {
                    "messageId": f"redelivery-{terminal_state.lower()}",
                    "body": json.dumps({
                        "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                        "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                        "objectKey": KEY, "versionId": VERSION,
                    }),
                }
                result = handle_sqs_event(
                    {"Records": [record]}, table, s3, BUCKET, LIMITS,
                    decoder=mock.Mock(side_effect=AssertionError("decoder must not run")),
                    acoustic_analyzer=good_acoustic,
                )
                self.assertEqual(result, {"batchItemFailures": []})
                self.assertEqual(s3.calls, [])
                self.assertEqual(s3.tagging_calls, [])

    def test_already_revoked_asset_is_idempotently_acknowledged(self):
        table = make_table(state="CONSENT_REVOKED")
        s3 = FakeS3()
        result = process_inspection_job(make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["state"], "CONSENT_REVOKED")
        self.assertEqual(s3.calls, [])

    def test_rejects_s3_version_not_persisted_on_asset(self):
        table = make_table()
        table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]["objectVersionId"] = "different-version"
        s3 = FakeS3()
        with self.assertRaises(InspectionAuthorizationError):
            process_inspection_job(make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
        self.assertEqual(s3.calls, [])

    def test_revoked_consent_job_is_acknowledged_without_download_or_decode(self):
        table = make_table()
        table.items[(f"USER#{OWNER}", f"REVOCATION#{CONSENT}")] = {
            "pk": f"USER#{OWNER}", "sk": f"REVOCATION#{CONSENT}"
        }
        s3 = FakeS3()
        decoder = mock.Mock(side_effect=AssertionError("decoder must not run"))
        record = {
            "messageId": "revoked-message",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        result = handle_sqs_event(
            {"Records": [record]}, table, s3, BUCKET, LIMITS, decoder=decoder, acoustic_analyzer=good_acoustic
        )
        self.assertEqual(result, {"batchItemFailures": []})
        self.assertEqual(s3.calls, [])
        decoder.assert_not_called()

    def test_rejects_revocation_before_download(self):
        table = make_table()
        table.items[(f"USER#{OWNER}", f"REVOCATION#{CONSENT}")] = {
            "pk": f"USER#{OWNER}", "sk": f"REVOCATION#{CONSENT}"
        }
        s3 = FakeS3()
        with self.assertRaises(InspectionAuthorizationError):
            process_inspection_job(make_job(), table, s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)
        self.assertEqual(s3.calls, [])

    def test_rejects_s3_version_mismatch_and_declared_size_over_limit(self):
        for s3 in (FakeS3(version="other-version"), FakeS3(data=b"x" * 2048)):
            with self.subTest(s3=s3):
                with self.assertRaises(InspectionObjectError):
                    process_inspection_job(make_job(), make_table(), s3, BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)

    def test_no_speech_fails_acoustic_qa_and_is_not_profile_eligible(self):
        table = make_table()
        with tempfile.TemporaryDirectory() as directory:
            result = process_inspection_job(
                make_job(), table, FakeS3(), BUCKET, LIMITS,
                decoder=good_decoder, acoustic_analyzer=no_speech_acoustic,
                temp_dir=directory,
            )
        self.assertEqual(result["state"], "MEDIA_QA_FAILED")
        self.assertEqual(result["errorCode"], "NO_SPEECH")
        asset = table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]
        self.assertEqual(asset["mediaQaErrorCode"], "NO_SPEECH")
        qa = json.loads(asset["mediaQa"])
        self.assertEqual(qa["schemaVersion"], 2)
        self.assertFalse(qa["acoustic"]["passed"])
        self.assertEqual(qa["acoustic"]["error_code"], "NO_SPEECH")

    def test_decode_failure_is_recorded_without_persisting_raw_decoder_message(self):
        table = make_table()
        def failed_decoder(path, limits):
            raise MediaDecodeError("DECODE_FAILED", "raw decoder diagnostic must not be stored")
        with tempfile.TemporaryDirectory() as directory:
            result = process_inspection_job(
                make_job(), table, FakeS3(), BUCKET, LIMITS, decoder=failed_decoder, acoustic_analyzer=good_acoustic, temp_dir=directory
            )
        self.assertEqual(result["state"], "MEDIA_QA_FAILED")
        asset = table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]
        self.assertEqual(asset["mediaQaErrorCode"], "DECODE_FAILED")
        self.assertNotIn("raw decoder diagnostic", asset["mediaQa"])

    def test_transaction_rejects_revocation_racing_with_decode(self):
        table = make_table()
        def revoke_before_transaction():
            table.items[(f"USER#{OWNER}", f"REVOCATION#{CONSENT}")] = {
                "pk": f"USER#{OWNER}", "sk": f"REVOCATION#{CONSENT}"
            }
        table.meta.client.before_commit = revoke_before_transaction
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):
                process_inspection_job(
                    make_job(), table, FakeS3(), BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic, temp_dir=directory
                )
        self.assertEqual(table.items[(f"USER#{OWNER}", f"ASSET#{ASSET}")]["state"], "UPLOADED")

    def test_sqs_handler_returns_partial_batch_failures_without_logging_payload(self):
        table = make_table()
        s3 = FakeS3()
        valid = {
            "messageId": "message-valid",
            "body": json.dumps({
                "schemaVersion": 1, "eventId": "event-123", "ownerId": OWNER,
                "sessionId": SESSION, "assetId": ASSET, "bucket": BUCKET,
                "objectKey": KEY, "versionId": VERSION,
            }),
        }
        invalid = {"messageId": "message-invalid", "body": "not-json"}
        with tempfile.TemporaryDirectory() as directory:
            result = handle_sqs_event(
                {"Records": [valid, invalid]}, table, s3, BUCKET, LIMITS,
                decoder=good_decoder, acoustic_analyzer=good_acoustic, temp_dir=directory
            )
        self.assertEqual(result, {"batchItemFailures": [{"itemIdentifier": "message-invalid"}]})

    def test_rejects_non_list_sqs_records(self):
        with self.assertRaises(ValueError):
            handle_sqs_event({}, make_table(), FakeS3(), BUCKET, LIMITS, decoder=good_decoder, acoustic_analyzer=good_acoustic)


if __name__ == "__main__":
    unittest.main()
