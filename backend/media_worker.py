"""SQS media-inspection worker core with tenant, consent and object-version checks.

Queue payloads are untrusted identifiers, never authorization. The worker
re-reads ownership/session/consent state and reads the exact versioned S3 object
before invoking the bounded decoder. Final state changes use a DynamoDB
transaction that fails if consent has been revoked concurrently.
"""
import json
import os
from dataclasses import asdict
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import boto3

try:
    from .media_acoustic_qa import AcousticQaError, AcousticQaResult, inspect_acoustic_quality
    from .media_decoder import DecoderLimits, MediaDecodeError, inspect_audio_file
    from .media_inspection import InvalidInspectionJob, parse_sqs_record
    from .media_malware_gate import MalwareScanState, get_versioned_malware_scan_state
    from .media_signature import validate_media_file_signature
except ImportError:  # direct module import in the existing unittest harness
    from media_acoustic_qa import AcousticQaError, AcousticQaResult, inspect_acoustic_quality
    from media_decoder import DecoderLimits, MediaDecodeError, inspect_audio_file
    from media_inspection import InvalidInspectionJob, parse_sqs_record
    from media_malware_gate import MalwareScanState, get_versioned_malware_scan_state
    from media_signature import validate_media_file_signature


class InspectionAuthorizationError(RuntimeError):
    """The queued job no longer refers to an authorized, processable asset."""


class InspectionConsentRevoked(InspectionAuthorizationError):
    """Consent was revoked; acknowledge the job without processing media."""


class InspectionMalwareScanPending(RuntimeError):
    """The exact object version has not received a clean malware scan result yet."""


class InspectionMalwareBlocked(RuntimeError):
    """The malware scan found a threat or requires manual review."""


class InspectionObjectError(RuntimeError):
    """The requested S3 object version is missing or inconsistent."""


def _get_item(table, owner_id: str, sort_key: str) -> dict | None:
    result = table.get_item(
        Key={"pk": f"USER#{owner_id}", "sk": sort_key},
        ConsistentRead=True,
    )
    return result.get("Item")


def _read_versioned_object(s3, job, max_file_bytes: int, temp_dir: str | None = None) -> str:
    result = s3.get_object(
        Bucket=job.bucket,
        Key=job.object_key,
        VersionId=job.version_id,
    )
    if result.get("VersionId") != job.version_id:
        body = result.get("Body")
        if body is not None:
            body.close()
        raise InspectionObjectError("S3 returned a different object version.")
    length = result.get("ContentLength")
    if not isinstance(length, int) or isinstance(length, bool) or length < 1 or length > max_file_bytes:
        body = result.get("Body")
        if body is not None:
            body.close()
        raise InspectionObjectError("S3 object size is outside the configured inspection limit.")

    body = result.get("Body")
    if body is None:
        raise InspectionObjectError("S3 did not return an object body.")

    temp = tempfile.NamedTemporaryFile(prefix="voice-inspect-", suffix=".media", dir=temp_dir, delete=False)
    path = temp.name
    total = 0
    try:
        with temp:
            while True:
                chunk = body.read(64 * 1024)
                if not chunk:
                    break
                if not isinstance(chunk, (bytes, bytearray)):
                    raise InspectionObjectError("S3 returned a non-binary media stream.")
                total += len(chunk)
                if total > max_file_bytes or total > length:
                    raise InspectionObjectError("S3 object stream exceeded its declared size.")
                temp.write(chunk)
        if total != length:
            raise InspectionObjectError("S3 object stream did not match its declared size.")
        return path
    except Exception:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        raise
    finally:
        close = getattr(body, "close", None)
        if callable(close):
            close()


def _authorize_job(table, job) -> tuple[dict, dict, dict]:
    asset = _get_item(table, job.owner_id, f"ASSET#{job.asset_id}")
    if not asset:
        raise InspectionAuthorizationError("Asset record was not found.")
    if (
        asset.get("entityType") != "ASSET"
        or asset.get("assetId") != job.asset_id
        or asset.get("sessionId") != job.session_id
        or asset.get("objectKey") != job.object_key
        or asset.get("objectVersionId") != job.version_id
    ):
        raise InspectionAuthorizationError("Asset record does not match the queued object version.")

    # SQS is at-least-once. A redelivery after a successful terminal transition
    # must be acknowledged without downloading or decoding the media again.
    if asset.get("state") in {
        "MEDIA_QA_PASSED", "MEDIA_QA_FAILED", "CONSENT_REVOKED",
        "QUARANTINED", "MALWARE_SCAN_REVIEW",
    }:
        return asset, None, None
    if asset.get("state") != "UPLOADED":
        raise InspectionAuthorizationError("Asset record is not awaiting media inspection.")

    session = _get_item(table, job.owner_id, f"SESSION#{job.session_id}")
    if not session or session.get("sessionId") != job.session_id:
        raise InspectionAuthorizationError("Recording session was not found.")
    consent_id = session.get("consentId")
    if not isinstance(consent_id, str) or not consent_id:
        raise InspectionAuthorizationError("Recording session has no consent reference.")

    consent = _get_item(table, job.owner_id, f"CONSENT#{consent_id}")
    if not consent or consent.get("consentId") != consent_id:
        raise InspectionAuthorizationError("Required recording consent is unavailable.")

    revocation = _get_item(table, job.owner_id, f"REVOCATION#{consent_id}")
    if revocation:
        raise InspectionConsentRevoked("Recording consent has been revoked.")
    if (
        consent.get("state") != "ACTIVE"
        or consent.get("authorizationConfirmed") is not True
        or "recording_capture" not in consent.get("purposes", [])
    ):
        raise InspectionAuthorizationError("Required recording consent is not active.")
    return asset, session, consent


def _commit_result(table, job, consent_id: str, state: str, qa: dict, error_code: str | None = None) -> None:
    """Atomically require active consent/no revocation and transition only UPLOADED."""
    client = table.meta.client
    expression_values = {
        ":uploaded": {"S": "UPLOADED"},
        ":target": {"S": state},
        ":qa": {"S": json.dumps(qa, separators=(",", ":"), sort_keys=True)},
        ":updated": {"S": datetime.now(timezone.utc).isoformat()},
    }
    update_expression = "SET #state = :target, mediaQa = :qa, updatedAt = :updated"
    if error_code:
        expression_values[":error"] = {"S": error_code}
        update_expression += ", mediaQaErrorCode = :error"

    client.transact_write_items(
        TransactItems=[
            {
                "ConditionCheck": {
                    "TableName": table.name,
                    "Key": {
                        "pk": {"S": f"USER#{job.owner_id}"},
                        "sk": {"S": f"CONSENT#{consent_id}"},
                    },
                    "ConditionExpression": "#state = :active AND authorizationConfirmed = :confirmed AND contains(purposes, :purpose)",
                    "ExpressionAttributeNames": {"#state": "state"},
                    "ExpressionAttributeValues": {
                        ":active": {"S": "ACTIVE"},
                        ":confirmed": {"BOOL": True},
                        ":purpose": {"S": "recording_capture"},
                    },
                }
            },
            {
                "ConditionCheck": {
                    "TableName": table.name,
                    "Key": {
                        "pk": {"S": f"USER#{job.owner_id}"},
                        "sk": {"S": f"REVOCATION#{consent_id}"},
                    },
                    "ConditionExpression": "attribute_not_exists(pk)",
                }
            },
            {
                "Update": {
                    "TableName": table.name,
                    "Key": {
                        "pk": {"S": f"USER#{job.owner_id}"},
                        "sk": {"S": f"ASSET#{job.asset_id}"},
                    },
                    "UpdateExpression": update_expression,
                    "ConditionExpression": "#state = :uploaded AND objectKey = :object_key AND objectVersionId = :version_id AND sessionId = :session_id",
                    "ExpressionAttributeNames": {"#state": "state"},
                    "ExpressionAttributeValues": {
                        **expression_values,
                        ":object_key": {"S": job.object_key},
                        ":version_id": {"S": job.version_id},
                        ":session_id": {"S": job.session_id},
                    },
                }
            },
        ]
    )


def _mark_malware_disposition(table, job, target_state: str, malware_status: str) -> None:
    """Persist a terminal malware disposition without downloading the object."""
    try:
        table.update_item(
            Key={"pk": f"USER#{job.owner_id}", "sk": f"ASSET#{job.asset_id}"},
            UpdateExpression="SET #state = :target, inspectionDispatchState = :blocked, malwareScanStatus = :malware_status, updatedAt = :updated",
            ConditionExpression="#state = :uploaded AND inspectionDispatchState = :queued",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":uploaded": "UPLOADED",
                ":queued": "QUEUED",
                ":target": target_state,
                ":blocked": "BLOCKED",
                ":malware_status": malware_status,
                ":updated": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception as exc:
        if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise


def process_inspection_job(
    job,
    table,
    s3,
    bucket_name: str,
    limits: DecoderLimits,
    decoder: Callable = inspect_audio_file,
    acoustic_analyzer: Callable = inspect_acoustic_quality,
    temp_dir: str | None = None,
) -> dict:
    """Authorize, download the exact object version, decode, run acoustic QA, and commit."""
    if job.bucket != bucket_name:
        raise InspectionAuthorizationError("Job bucket does not match worker configuration.")
    asset, session, consent = _authorize_job(table, job)
    if asset.get("state") in {"MEDIA_QA_PASSED", "MEDIA_QA_FAILED", "CONSENT_REVOKED", "QUARANTINED", "MALWARE_SCAN_REVIEW"}:
        return {"assetId": job.asset_id, "state": asset["state"], "idempotent": True, "errorCode": asset.get("mediaQaErrorCode")}
    malware_state = get_versioned_malware_scan_state(
        s3, bucket_name, job.object_key, job.version_id
    )
    if malware_state == MalwareScanState.PENDING:
        raise InspectionMalwareScanPending("The exact object version is awaiting a clean malware scan.")
    if malware_state == MalwareScanState.THREAT:
        _mark_malware_disposition(table, job, "QUARANTINED", malware_state.value)
        raise InspectionMalwareBlocked("The exact object version was flagged as malicious.")
    if malware_state == MalwareScanState.MANUAL_REVIEW:
        _mark_malware_disposition(table, job, "MALWARE_SCAN_REVIEW", malware_state.value)
        raise InspectionMalwareBlocked("The exact object version requires malware scan review.")
    path = _read_versioned_object(s3, job, limits.max_file_bytes, temp_dir=temp_dir)
    try:
        if not validate_media_file_signature(asset.get("contentType"), path):
            target_state = "MEDIA_QA_FAILED"
            error_code = "MEDIA_SIGNATURE_MISMATCH"
            qa = {
                "schemaVersion": 2,
                "objectVersionId": job.version_id,
                "technical": None,
                "acoustic": None,
                "result": "FAILED",
            }
            _authorize_job(table, job)
            _commit_result(table, job, consent["consentId"], target_state, qa, error_code)
            return {"assetId": job.asset_id, "state": target_state, "errorCode": error_code}
        try:
            inspection = decoder(path, limits)
            technical = {
                "fileSizeBytes": inspection.file_size_bytes,
                "durationSeconds": inspection.duration_seconds,
                "container": inspection.container,
                "codec": inspection.codec,
                "sampleRateHz": inspection.sample_rate_hz,
                "channels": inspection.channels,
            }
            try:
                acoustic = acoustic_analyzer(path, inspection.duration_seconds, limits)
                acoustic_metrics = asdict(acoustic)
                error_code = acoustic.error_code
            except AcousticQaError as exc:
                acoustic_metrics = {"schema_version": 1, "passed": False, "error_code": exc.code}
                error_code = exc.code
            target_state = "MEDIA_QA_PASSED" if error_code is None else "MEDIA_QA_FAILED"
            qa = {
                "schemaVersion": 2,
                "objectVersionId": job.version_id,
                "technical": technical,
                "acoustic": acoustic_metrics,
                "result": "PASSED" if error_code is None else "FAILED",
            }
        except MediaDecodeError as exc:
            qa = {
                "schemaVersion": 2,
                "objectVersionId": job.version_id,
                "technical": None,
                "acoustic": None,
                "result": "FAILED",
            }
            target_state = "MEDIA_QA_FAILED"
            error_code = exc.code

        # Re-read before transaction for early, clear rejection. The transaction
        # below is the race-safe final gate against a concurrent revocation.
        _authorize_job(table, job)
        _commit_result(table, job, consent["consentId"], target_state, qa, error_code)
        return {"assetId": job.asset_id, "state": target_state, "errorCode": error_code}
    finally:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def handle_sqs_event(
    event: dict,
    table,
    s3,
    bucket_name: str,
    limits: DecoderLimits,
    decoder: Callable = inspect_audio_file,
    acoustic_analyzer: Callable = inspect_acoustic_quality,
    temp_dir: str | None = None,
) -> dict:
    """Process SQS records independently and return partial batch failures."""
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list):
        raise ValueError("SQS event Records must be a list.")
    failures = []
    for record in records:
        message_id = record.get("messageId") if isinstance(record, dict) else None
        try:
            job = parse_sqs_record(record, bucket_name)
            process_inspection_job(
                job, table, s3, bucket_name, limits, decoder=decoder,
                acoustic_analyzer=acoustic_analyzer, temp_dir=temp_dir
            )
        except (InspectionConsentRevoked, InspectionMalwareBlocked):
            # Consent revocation and malware dispositions are terminal for this message.
            continue
        except Exception:
            # Do not log payloads, object keys, user IDs, audio, or decoder output.
            failures.append({"itemIdentifier": message_id or "unknown"})
    return {"batchItemFailures": failures}


def lambda_handler(event, context):
    table_name = os.environ["TABLE_NAME"]
    bucket_name = os.environ["MEDIA_BUCKET"]
    limits = DecoderLimits(
        max_duration_seconds=float(os.environ["MAX_MEDIA_DURATION_SECONDS"]),
        max_file_bytes=int(os.environ.get("MAX_MEDIA_BYTES", 200 * 1024 * 1024)),
        timeout_seconds=int(os.environ.get("MEDIA_DECODE_TIMEOUT_SECONDS", 120)),
    )
    dynamodb = boto3.resource("dynamodb")
    s3 = boto3.client("s3")
    table = dynamodb.Table(table_name)
    return handle_sqs_event(event, table, s3, bucket_name, limits)
