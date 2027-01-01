import json
import math
import os
import re
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Attr, Key
try:
    from .media_malware_gate import MalwareScanState, get_versioned_malware_scan_state
except ImportError:  # direct module import in the unittest harness
    from media_malware_gate import MalwareScanState, get_versioned_malware_scan_state
from botocore.config import Config

dynamodb = boto3.resource("dynamodb")
s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
sqs = boto3.client("sqs")
inspection_queue_url = os.environ.get("INSPECTION_QUEUE_URL", "")
table = dynamodb.Table(os.environ["TABLE_NAME"])
bucket = os.environ["MEDIA_BUCKET"]
MAX_BYTES = 200 * 1024 * 1024
PART_BYTES = 8 * 1024 * 1024
ALLOWED_TYPES = {"audio/webm", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav"}
REQUIRED_SEGMENTS = ("segment-01", "segment-02", "segment-03", "segment-04")
PENDING_ASSET_STATES = {"UPLOAD_PENDING", "COMPLETING", "CANCELING", "UPLOADED"}
COMPLETED_ASSET_STATES = {"MEDIA_QA_PASSED"}
RETAKE_ASSET_STATES = {
    "CANCELED", "FAILED_COMPLETION", "REJECTED_SIZE", "REJECTED_METADATA",
    "REJECTED_FORMAT", "CONSENT_REVOKED", "MEDIA_QA_FAILED", "QUARANTINED",
    "MALWARE_SCAN_REVIEW",
}

OWNER_SEGMENT_RE = re.compile(r"^[A-Za-z0-9-]{1,128}$")
UUID_SEGMENT_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def user_storage_prefix(owner_id):
    """Return the only S3 namespace assigned to a verified Cognito subject."""
    if not isinstance(owner_id, str) or not OWNER_SEGMENT_RE.fullmatch(owner_id):
        raise ValueError("Authenticated owner identifier is invalid.")
    return f"raw/{owner_id}/"


def build_asset_object_key(owner_id, session_id, asset_id):
    """Build an exact owner/session/asset key; callers must not accept raw keys."""
    user_storage_prefix(owner_id)
    if not isinstance(session_id, str) or not UUID_SEGMENT_RE.fullmatch(session_id):
        raise ValueError("Session identifier is invalid.")
    if not isinstance(asset_id, str) or not UUID_SEGMENT_RE.fullmatch(asset_id):
        raise ValueError("Asset identifier is invalid.")
    return f"raw/{owner_id}/{session_id}/{asset_id}"


def consent_asset_index_keys(owner_id, consent_id, asset_id):
    """Return owner-scoped GSI keys linking a consent record to its assets."""
    user_storage_prefix(owner_id)
    if not isinstance(consent_id, str) or not UUID_SEGMENT_RE.fullmatch(consent_id):
        raise ValueError("Consent identifier is invalid.")
    if not isinstance(asset_id, str) or not UUID_SEGMENT_RE.fullmatch(asset_id):
        raise ValueError("Asset identifier is invalid.")
    return {
        "GSI2PK": f"USER#{owner_id}#CONSENT#{consent_id}",
        "GSI2SK": f"ASSET#{asset_id}",
    }


def reconcile_asset_index_keys(asset_id, next_action_at):
    """Return sparse global work-queue keys for an automated asset action."""
    if not isinstance(asset_id, str) or not UUID_SEGMENT_RE.fullmatch(asset_id):
        raise ValueError("Asset identifier is invalid.")
    if not isinstance(next_action_at, str) or not next_action_at:
        raise ValueError("Reconciliation timestamp is invalid.")
    return {
        "GSI1PK": "RECONCILE#ASSET",
        "GSI1SK": f"{next_action_at}#{asset_id}",
    }


def reconcile_asset_index_update_values(asset_id, next_action_at):
    """Return expression placeholders for an atomic GSI1 asset-work update."""
    keys = reconcile_asset_index_keys(asset_id, next_action_at)
    return {
        ":reconcile_pk": keys["GSI1PK"],
        ":reconcile_sk": keys["GSI1SK"],
    }


def reconcile_revocation_index_keys(owner_id, consent_id, next_action_at):
    """Return sparse GSI1 keys for pending consent-revocation cleanup."""
    user_storage_prefix(owner_id)
    if not isinstance(consent_id, str) or not UUID_SEGMENT_RE.fullmatch(consent_id):
        raise ValueError("Consent identifier is invalid.")
    if not isinstance(next_action_at, str) or not next_action_at:
        raise ValueError("Reconciliation timestamp is invalid.")
    return {
        "GSI1PK": "RECONCILE#REVOCATION",
        "GSI1SK": f"{next_action_at}#{owner_id}#{consent_id}",
    }


def reconcile_revocation_index_update_values(owner_id, consent_id, next_action_at):
    """Return expression placeholders for an atomic revocation-work update."""
    keys = reconcile_revocation_index_keys(owner_id, consent_id, next_action_at)
    return {
        ":reconcile_pk": keys["GSI1PK"],
        ":reconcile_sk": keys["GSI1SK"],
    }


def owned_asset_object_key(owner_id, asset):
    """Validate a persisted key against all three authenticated ownership fields."""
    if not isinstance(asset, dict):
        raise RuntimeError("Stored asset record is invalid.")
    try:
        expected = build_asset_object_key(owner_id, asset["sessionId"], asset["assetId"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Stored asset ownership metadata is invalid.") from exc
    if asset.get("objectKey") != expected:
        raise RuntimeError("Stored asset key does not match its authenticated owner.")
    return expected


def reconcile_asset_object_key(asset):
    """Validate a background-worker key against the owner partition in its DB record."""
    pk = asset.get("pk")
    if not isinstance(pk, str) or not pk.startswith("USER#"):
        raise RuntimeError("Stored asset owner partition is invalid.")
    owner_id = pk[len("USER#"):]
    asset_id = asset.get("assetId")
    if not isinstance(asset_id, str) or asset.get("sk") != f"ASSET#{asset_id}":
        raise RuntimeError("Stored asset sort key does not match its asset identifier.")
    return owned_asset_object_key(owner_id, asset)



def response(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body),
    }


def parse_body(event):
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64
            raw = base64.b64decode(raw).decode("utf-8")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Request body must be a JSON object.")
        return parsed
    except (ValueError, UnicodeDecodeError):
        raise ValueError("Request body must be valid JSON.")


def user_id(event):
    claims = (((event.get("requestContext") or {}).get("authorizer") or {})
              .get("jwt") or {}).get("claims") or {}
    value = claims.get("sub")
    if not value:
        raise PermissionError("A valid authenticated user is required.")
    return str(value)


def now():
    return datetime.now(timezone.utc).isoformat()


def enqueue_media_inspection(owner_id, session_id, asset_id, object_key, version_id):
    """Publish only an owner-scoped, persisted S3 object version for inspection."""
    if not isinstance(version_id, str) or not version_id or version_id == "null" or len(version_id) > 1024:
        raise ValueError("A valid versioned media object is required for inspection.")
    if not inspection_queue_url:
        raise RuntimeError("Media inspection queue is not configured.")
    payload = {
        "schemaVersion": 1,
        "eventId": str(uuid.uuid4()),
        "ownerId": owner_id,
        "sessionId": session_id,
        "assetId": asset_id,
        "bucket": bucket,
        "objectKey": build_asset_object_key(owner_id, session_id, asset_id),
        "versionId": version_id,
    }
    if payload["objectKey"] != object_key:
        raise RuntimeError("Stored media object key failed ownership validation.")
    return sqs.send_message(
        QueueUrl=inspection_queue_url,
        MessageBody=json.dumps(payload, separators=(",", ":"), sort_keys=True),
    )


def mark_media_inspection_queued(owner_id, asset_id, version_id):
    """Mark dispatch complete only after SQS confirms the message send."""
    table.update_item(
        Key={"pk": f"USER#{owner_id}", "sk": f"ASSET#{asset_id}"},
        UpdateExpression="SET inspectionDispatchState = :queued, inspectionQueuedAt = :updated REMOVE GSI1PK, GSI1SK",
        ConditionExpression="#state = :uploaded AND objectVersionId = :version_id AND inspectionDispatchState = :pending",
        ExpressionAttributeNames={"#state": "state"},
        ExpressionAttributeValues={
            ":uploaded": "UPLOADED",
            ":version_id": version_id,
            ":pending": "PENDING",
            ":queued": "QUEUED",
            ":updated": now(),
        },
    )


def dispatch_pending_inspection(owner_id, session_id, asset):
    """Retry a durable pending dispatch; duplicate sends are safe at the worker."""
    version_id = asset.get("objectVersionId")
    if asset.get("inspectionDispatchState") == "QUEUED":
        return "QUEUED"
    if asset.get("inspectionDispatchState") != "PENDING":
        raise RuntimeError("Asset does not have a pending inspection dispatch.")

    session = table.get_item(
        Key={"pk": f"USER#{owner_id}", "sk": f"SESSION#{session_id}"},
        ConsistentRead=True,
    ).get("Item")
    consent_id = session.get("consentId") if session else None
    consent = table.get_item(
        Key={"pk": f"USER#{owner_id}", "sk": f"CONSENT#{consent_id}"},
        ConsistentRead=True,
    ).get("Item") if consent_id else None
    revoked = table.get_item(
        Key={"pk": f"USER#{owner_id}", "sk": f"REVOCATION#{consent_id}"},
        ConsistentRead=True,
    ).get("Item") if consent_id else None
    if (
        not consent
        or consent.get("state") != "ACTIVE"
        or consent.get("authorizationConfirmed") is not True
        or "recording_capture" not in consent.get("purposes", [])
        or revoked
    ):
        table.update_item(
            Key={"pk": f"USER#{owner_id}", "sk": f"ASSET#{asset['assetId']}"},
            UpdateExpression="SET #state = :revoked, inspectionDispatchState = :blocked, updatedAt = :updated REMOVE GSI1PK, GSI1SK",
            ConditionExpression="#state = :uploaded AND inspectionDispatchState = :pending",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":uploaded": "UPLOADED", ":pending": "PENDING",
                ":revoked": "CONSENT_REVOKED", ":blocked": "BLOCKED", ":updated": now(),
            },
        )
        return "BLOCKED"

    object_key = owned_asset_object_key(owner_id, asset)
    malware_state = get_versioned_malware_scan_state(s3, bucket, object_key, version_id)
    if malware_state == MalwareScanState.PENDING:
        return "SCAN_PENDING"
    if malware_state in {MalwareScanState.THREAT, MalwareScanState.MANUAL_REVIEW}:
        target_state = "QUARANTINED" if malware_state == MalwareScanState.THREAT else "MALWARE_SCAN_REVIEW"
        table.update_item(
            Key={"pk": f"USER#{owner_id}", "sk": f"ASSET#{asset['assetId']}"},
            UpdateExpression="SET #state = :target_state, inspectionDispatchState = :blocked, malwareScanStatus = :malware_status, updatedAt = :updated REMOVE GSI1PK, GSI1SK",
            ConditionExpression="#state = :uploaded AND inspectionDispatchState = :pending",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":uploaded": "UPLOADED", ":pending": "PENDING",
                ":target_state": target_state, ":blocked": "BLOCKED",
                ":malware_status": malware_state.value, ":updated": now(),
            },
        )
        return target_state
    enqueue_media_inspection(owner_id, session_id, asset["assetId"], object_key, version_id)
    mark_media_inspection_queued(owner_id, asset["assetId"], version_id)
    return "QUEUED"


def validate_uploaded_object(head, asset, session_id, asset_id):
    actual_size = int(head.get("ContentLength", 0))
    if actual_size < 1 or actual_size != asset["expectedSizeBytes"] or actual_size > MAX_BYTES:
        return "MEDIA_SIZE_MISMATCH"
    actual_type = str(head.get("ContentType", "")).split(";", 1)[0].strip().lower()
    expected_type = str(asset.get("contentType", "")).split(";", 1)[0].strip().lower()
    metadata = head.get("Metadata") or {}
    if actual_type != expected_type or metadata.get("session-id") != session_id or metadata.get("asset-id") != asset_id:
        return "MEDIA_METADATA_MISMATCH"
    return None

def validate_media_signature(content_type, header):
    """Check only the container/file signature; this does not decode or sanitize media."""
    media_type = str(content_type or "").split(";", 1)[0].strip().lower()
    if not isinstance(header, (bytes, bytearray)):
        return False
    if media_type == "audio/webm":
        return header.startswith(b"\x1a\x45\xdf\xa3")
    if media_type == "audio/mp4":
        return len(header) >= 12 and header[4:8] == b"ftyp"
    if media_type == "audio/mpeg":
        return header.startswith(b"ID3") or (
            len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0
        )
    if media_type in {"audio/wav", "audio/x-wav"}:
        return len(header) >= 12 and header[:4] in {b"RIFF", b"RF64"} and header[8:12] == b"WAVE"
    return False


def read_media_header(object_key, version_id=None):
    args = {"Bucket": bucket, "Key": object_key, "Range": "bytes=0-63"}
    if version_id:
        args["VersionId"] = version_id
    result = s3.get_object(**args)
    body = result.get("Body")
    if body is None:
        raise RuntimeError("S3 did not return the requested media header.")
    try:
        return body.read(64)
    finally:
        close = getattr(body, "close", None)
        if callable(close):
            close()



def find_current_object_version(object_key):
    """Return one unambiguous current exact-key version without reading object bytes."""
    versions = []
    delete_markers = []
    key_marker = None
    version_marker = None
    while True:
        args = {"Bucket": bucket, "Prefix": object_key}
        if key_marker is not None:
            args["KeyMarker"] = key_marker
        if version_marker is not None:
            args["VersionIdMarker"] = version_marker
        page = s3.list_object_versions(**args)
        versions.extend(item for item in page.get("Versions", []) if item.get("Key") == object_key)
        delete_markers.extend(item for item in page.get("DeleteMarkers", []) if item.get("Key") == object_key)
        if not page.get("IsTruncated"):
            break
        next_key = page.get("NextKeyMarker")
        next_version = page.get("NextVersionIdMarker")
        if not next_key or (next_key == key_marker and next_version == version_marker):
            raise RuntimeError("S3 returned an invalid object-version pagination marker.")
        key_marker, version_marker = next_key, next_version

    all_versions = versions + delete_markers
    latest = [item for item in all_versions if item.get("IsLatest") is True]
    if not latest:
        if all_versions:
            raise RuntimeError("S3 object-version listing did not identify a current version.")
        return None
    if len(latest) != 1:
        raise RuntimeError("S3 returned an ambiguous latest object-version state.")
    current = latest[0]
    if current in delete_markers:
        return None
    version_id = current.get("VersionId")
    size = current.get("Size")
    if not isinstance(version_id, str) or not version_id or version_id == "null" or len(version_id) > 1024:
        raise RuntimeError("S3 current object version identifier is invalid.")
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        raise RuntimeError("S3 current object version size is invalid.")
    return {"versionId": version_id, "size": size}


MAX_VERSION_DELETE_BATCHES = 10
MAX_VERSION_DELETE_BATCH_SIZE = 1000


class ObjectVersionCleanupIncomplete(Exception):
    """Retryable signal that bounded deletion needs another reconciliation pass."""


def delete_all_exact_object_versions(object_key):
    """Delete exact-key versions in bounded batches and verify the key is empty.

    Each pass re-reads the first S3 version-list page. This avoids retaining an
    unbounded version history in memory and avoids pagination-marker instability
    caused by deleting entries while walking later pages. Exact-key filtering
    protects neighboring keys that merely share the requested prefix.
    """
    deleted_count = 0
    for _batch_number in range(MAX_VERSION_DELETE_BATCHES):
        page = s3.list_object_versions(
            Bucket=bucket,
            Prefix=object_key,
            MaxKeys=MAX_VERSION_DELETE_BATCH_SIZE,
        )
        entries = [
            item
            for item in page.get("Versions", []) + page.get("DeleteMarkers", [])
            if item.get("Key") == object_key
        ]
        if not entries:
            return deleted_count

        # Validate the entire batch before deleting any entry from it.
        for entry in entries:
            version_id = entry.get("VersionId")
            if (
                not isinstance(version_id, str)
                or not version_id
                or version_id == "null"
                or len(version_id) > 1024
            ):
                raise RuntimeError(
                    "S3 returned an invalid version identifier during consent cleanup."
                )

        result = s3.delete_objects(
            Bucket=bucket,
            Delete={
                "Objects": [
                    {"Key": object_key, "VersionId": entry["VersionId"]}
                    for entry in entries
                ],
                "Quiet": True,
            },
        )
        # DeleteObjects can partially fail while returning HTTP 200. Never
        # treat a partial response as completion; re-raise through the retry
        # path so the next pass re-lists the remaining exact-key versions.
        if result.get("Errors"):
            raise ObjectVersionCleanupIncomplete(
                "S3 reported one or more version-delete failures; cleanup will retry."
            )
        deleted_count += len(entries)

    # Do one final bounded check. If work remains, propagate a retryable error
    # rather than marking consent cleanup complete or retaining an unbounded loop.
    page = s3.list_object_versions(
        Bucket=bucket,
        Prefix=object_key,
        MaxKeys=MAX_VERSION_DELETE_BATCH_SIZE,
    )
    if any(
        item.get("Key") == object_key
        for item in page.get("Versions", []) + page.get("DeleteMarkers", [])
    ):
        raise ObjectVersionCleanupIncomplete(
            "S3 object version cleanup exceeded its per-invocation batch budget."
        )
    return deleted_count

def cleanup_revoked_asset(asset, session):
    """Abort multipart work and delete only a verified S3 object version."""
    object_key = reconcile_asset_object_key(asset)
    state = asset.get("state")
    if asset.get("uploadId") and state in {"UPLOAD_PENDING", "COMPLETING", "CANCELING"}:
        try:
            s3.abort_multipart_upload(
                Bucket=bucket, Key=object_key, UploadId=asset["uploadId"]
            )
        except Exception as exc:
            if getattr(exc, "response", {}).get("Error", {}).get("Code") != "NoSuchUpload":
                raise

    cleanup_state = "COMPLETE"
    try:
        delete_all_exact_object_versions(object_key)
    except RuntimeError:
        # Malformed or ambiguous S3 version state requires human review.
        cleanup_state = "MANUAL_REVIEW"

    table.update_item(
        Key={"pk": asset["pk"], "sk": asset["sk"]},
        UpdateExpression="SET #state = :revoked, inspectionDispatchState = :blocked, consentCleanupState = :cleanup_state, consentCleanupUpdatedAt = :updated REMOVE GSI1PK, GSI1SK",
        ConditionExpression="#state = :current_state",
        ExpressionAttributeNames={"#state": "state"},
        ExpressionAttributeValues={
            ":revoked": "CONSENT_REVOKED",
            ":blocked": "BLOCKED",
            ":cleanup_state": cleanup_state,
            ":updated": now(),
            ":current_state": state,
        },
    )
    return cleanup_state


def reconcile_handler(event, context):
    """Recover stale multipart completions without replaying client-supplied part lists."""
    from datetime import timedelta

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
    scan_args = {
        # The table is already scanned for stale uploads. Include all asset
        # records so consent revocation can clean up old and terminal uploads.
        "FilterExpression": Attr("entityType").is_in(["ASSET", "CONSENT_REVOCATION"]),
        "ProjectionExpression": "pk, sk, entityType, assetId, sessionId, consentId, objectKey, objectVersionId, inspectionDispatchState, consentCleanupState, cleanupState, uploadId, contentType, expectedSizeBytes, #state, updatedAt",
        "ExpressionAttributeNames": {"#state": "state"},
    }
    examined = 0
    recovered = 0
    failed = 0
    revocation_records = []
    revocation_progress = {}
    unresolved_by_owner = {}
    while True:
        page = table.scan(**scan_args)
        for asset in page.get("Items", []):
            if asset.get("entityType") == "CONSENT_REVOCATION":
                revocation_records.append(asset)
                continue
            if asset.get("entityType") != "ASSET":
                continue
            try:
                pk = asset.get("pk", "")
                if not isinstance(pk, str) or not pk.startswith("USER#"):
                    raise RuntimeError("Stored asset owner partition is invalid.")
                session = table.get_item(
                    Key={"pk": asset["pk"], "sk": f"SESSION#{asset['sessionId']}"},
                    ConsistentRead=True,
                ).get("Item")
                consent_id = session.get("consentId") if session else None
                if not session or not consent_id:
                    raise RuntimeError("Asset session or consent reference is unavailable.")
                revoked = bool(table.get_item(
                    Key={"pk": asset["pk"], "sk": f"REVOCATION#{consent_id}"},
                    ConsistentRead=True,
                ).get("Item"))
                if revoked:
                    progress_key = (asset["pk"], consent_id)
                    progress = revocation_progress.setdefault(progress_key, {"pending": 0, "manual": 0})
                    existing_cleanup = asset.get("consentCleanupState")
                    if existing_cleanup in {"COMPLETE", "MANUAL_REVIEW"}:
                        cleanup_state = existing_cleanup
                    else:
                        try:
                            cleanup_state = cleanup_revoked_asset(asset, session)
                            recovered += 1
                        except Exception:
                            failed += 1
                            cleanup_state = "PENDING"
                    if cleanup_state == "MANUAL_REVIEW":
                        progress["manual"] += 1
                    elif cleanup_state != "COMPLETE":
                        progress["pending"] += 1
                    continue
            except Exception:
                failed += 1
                owner_partition = asset.get("pk")
                if isinstance(owner_partition, str) and owner_partition.startswith("USER#"):
                    unresolved_by_owner[owner_partition] = True
                continue

            if asset.get("state") == "UPLOADED" and asset.get("inspectionDispatchState") == "PENDING":
                try:
                    pk = asset.get("pk", "")
                    if not isinstance(pk, str) or not pk.startswith("USER#"):
                        raise RuntimeError("Stored asset owner partition is invalid.")
                    owner_id = pk[len("USER#"):]
                    dispatch_state = dispatch_pending_inspection(owner_id, asset["sessionId"], asset)
                    if dispatch_state in {"QUEUED", "BLOCKED"}:
                        recovered += 1
                except Exception:
                    failed += 1
                continue
            if asset.get("state") not in {"COMPLETING", "CANCELING"}:
                continue
            try:
                updated_at = datetime.fromisoformat(str(asset.get("updatedAt", "")).replace("Z", "+00:00"))
                if updated_at.tzinfo is None or updated_at >= cutoff:
                    continue
            except (TypeError, ValueError):
                continue

            examined += 1
            try:
                object_key = reconcile_asset_object_key(asset)
            except RuntimeError:
                failed += 1
                continue
            try:
                current_object = find_current_object_version(object_key)
            except Exception:
                failed += 1
                continue
            object_exists = current_object is not None

            if asset.get("state") == "CANCELING":
                try:
                    version_id = current_object.get("versionId") if current_object else None
                    if version_id:
                        s3.delete_object(Bucket=bucket, Key=object_key, VersionId=version_id)
                    else:
                        s3.abort_multipart_upload(
                            Bucket=bucket, Key=object_key, UploadId=asset["uploadId"]
                        )
                except Exception as exc:
                    if getattr(exc, "response", {}).get("Error", {}).get("Code") != "NoSuchUpload":
                        failed += 1
                        continue
                try:
                    table.update_item(
                        Key={"pk": asset["pk"], "sk": asset["sk"]},
                        UpdateExpression="SET #state = :target, updatedAt = :updated REMOVE expiresIn, GSI1PK, GSI1SK",
                        ConditionExpression="#state = :canceling",
                        ExpressionAttributeNames={"#state": "state"},
                        ExpressionAttributeValues={
                            ":target": "CANCELED", ":canceling": "CANCELING", ":updated": now()
                        },
                    )
                    recovered += 1
                except Exception as exc:
                    if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                        raise
                continue
            if not object_exists:
                try:
                    s3.abort_multipart_upload(
                        Bucket=bucket, Key=object_key, UploadId=asset["uploadId"]
                    )
                except Exception as exc:
                    if getattr(exc, "response", {}).get("Error", {}).get("Code") != "NoSuchUpload":
                        failed += 1
                        continue
                target_state = "FAILED_COMPLETION"
                size = None
            else:
                session_id = asset["sessionId"]
                session = table.get_item(
                    Key={"pk": asset["pk"], "sk": f"SESSION#{session_id}"},
                    ConsistentRead=True,
                ).get("Item")
                consent_id = session.get("consentId") if session else None
                revoked = bool(consent_id and table.get_item(
                    Key={"pk": asset["pk"], "sk": f"REVOCATION#{consent_id}"},
                    ConsistentRead=True,
                ).get("Item"))
                version_id = current_object["versionId"]
                actual_size = current_object["size"]
                if revoked:
                    try:
                        delete_all_exact_object_versions(object_key)
                    except Exception:
                        # Keep the asset in its current recoverable state; a later
                        # reconciliation pass retries exact-version cleanup.
                        failed += 1
                        continue
                    target_state = "CONSENT_REVOKED"
                    size = None
                elif actual_size != asset.get("expectedSizeBytes") or actual_size > MAX_BYTES:
                    target_state = "REJECTED_SIZE"
                    size = None
                else:
                    target_state = "UPLOADED"
                    size = actual_size

            updated = now()
            values = {":target": target_state, ":completing": "COMPLETING", ":updated": updated}
            update = "SET #state = :target, updatedAt = :updated REMOVE expiresIn, GSI1PK, GSI1SK"
            if size is not None:
                update = "SET #state = :target, updatedAt = :updated, actualSizeBytes = :size, objectVersionId = :version_id, inspectionDispatchState = :dispatch_pending, GSI1PK = :reconcile_pk, GSI1SK = :reconcile_sk REMOVE expiresIn"
                values[":size"] = size
                values[":version_id"] = version_id
                values[":dispatch_pending"] = "PENDING"
                values.update(reconcile_asset_index_update_values(asset["assetId"], updated))
            try:
                table.update_item(
                    Key={"pk": asset["pk"], "sk": asset["sk"]},
                    UpdateExpression=update,
                    ConditionExpression="#state = :completing",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues=values,
                )
                recovered += 1
            except Exception as exc:
                if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise

        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_args["ExclusiveStartKey"] = last_key

    for revocation in revocation_records:
        progress = revocation_progress.get(
            (revocation["pk"], revocation["consentId"]),
            {"pending": 0, "manual": 0},
        )
        if unresolved_by_owner.get(revocation["pk"]) or progress["manual"]:
            cleanup_status = "MANUAL_REVIEW"
        elif progress["pending"]:
            cleanup_status = "PROCESSING"
        else:
            cleanup_status = "COMPLETE"
        updated = now()
        update_expression = "SET cleanupState = :cleanup_status, cleanupUpdatedAt = :updated"
        update_values = {
            ":cleanup_status": cleanup_status,
            ":current_status": revocation.get("cleanupState", "REQUESTED"),
            ":updated": updated,
        }
        if cleanup_status == "PROCESSING":
            owner_id = revocation["pk"].removeprefix("USER#")
            update_expression = "SET cleanupState = :cleanup_status, cleanupUpdatedAt = :updated, GSI1PK = :reconcile_pk, GSI1SK = :reconcile_sk"
            update_values.update(
                reconcile_revocation_index_update_values(owner_id, revocation["consentId"], updated)
            )
        elif cleanup_status == "COMPLETE":
            update_expression += " REMOVE GSI1PK, GSI1SK"
        try:
            table.update_item(
                Key={"pk": revocation["pk"], "sk": revocation["sk"]},
                UpdateExpression=update_expression,
                ConditionExpression="cleanupState = :current_status",
                ExpressionAttributeValues=update_values,
            )
        except Exception as exc:
            if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                failed += 1

    summary = {"examined": examined, "recovered": recovered, "failed": failed}
    print(json.dumps({"level": "INFO", "message": "upload_reconciliation_complete", **summary}))
    return summary


def handler(event, context):
    try:
        uid = user_id(event)
        method = event.get("requestContext", {}).get("http", {}).get("method", "")
        route = event.get("routeKey", "")
        path_parameters = event.get("pathParameters") or {}

        if method == "POST" and route == "POST /consent-records":
            body = parse_body(event)
            speaker_type = body.get("speakerType")
            terms_version = body.get("termsVersion")
            purposes = body.get("purposes")
            allowed_purposes = {"recording_capture", "voice_profile_creation", "ai_video_generation", "third_party_provider_processing"}
            if speaker_type not in {"own_voice", "explicitly_authorized_speaker"}:
                return response(400, {"error": {"code": "INVALID_SPEAKER_TYPE", "message": "Speaker type is not supported."}})
            if not isinstance(terms_version, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", terms_version):
                return response(400, {"error": {"code": "INVALID_TERMS_VERSION", "message": "A valid terms version is required."}})
            if not isinstance(purposes, list) or not purposes or any(not isinstance(p, str) for p in purposes) or len(purposes) != len(set(purposes)) or any(p not in allowed_purposes for p in purposes):
                return response(400, {"error": {"code": "INVALID_PURPOSES", "message": "One or more supported consent purposes are required."}})
            if body.get("authorizationConfirmed") is not True:
                return response(403, {"error": {"code": "AUTHORIZATION_REQUIRED", "message": "Explicit authorization confirmation is required."}})
            consent_id = str(uuid.uuid4())
            created = now()
            table.put_item(Item={
                "pk": f"USER#{uid}", "sk": f"CONSENT#{consent_id}",
                "entityType": "CONSENT_RECORD", "consentId": consent_id,
                "schemaVersion": 1, "termsVersion": terms_version,
                "speakerType": speaker_type, "purposes": purposes,
                "state": "ACTIVE", "authorizationConfirmed": True,
                "createdAt": created,
            }, ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)")
            return response(201, {"consentId": consent_id, "state": "ACTIVE", "schemaVersion": 1, "createdAt": created})

        if method == "POST" and route == "POST /consent-records/{consentId}/revoke":
            consent_id = path_parameters.get("consentId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", consent_id):
                return response(400, {"error": {"code": "INVALID_CONSENT_REFERENCE", "message": "Consent reference is invalid."}})
            consent = table.get_item(Key={"pk": f"USER#{uid}", "sk": f"CONSENT#{consent_id}"}, ConsistentRead=True).get("Item")
            if not consent:
                return response(404, {"error": {"code": "CONSENT_NOT_FOUND", "message": "Consent record was not found."}})
            existing_revocation = table.get_item(Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{consent_id}"}, ConsistentRead=True).get("Item")
            if existing_revocation:
                return response(200, {
                    "consentId": consent_id,
                    "state": "REVOKED",
                    "revokedAt": existing_revocation["revokedAt"],
                    "cleanupState": existing_revocation.get("cleanupState", "REQUESTED"),
                })
            revoked_at = now()
            try:
                table.put_item(Item={
                    "pk": f"USER#{uid}", "sk": f"REVOCATION#{consent_id}",
                    "entityType": "CONSENT_REVOCATION", "consentId": consent_id,
                    "revokedAt": revoked_at, "cleanupState": "REQUESTED",
                    **reconcile_revocation_index_keys(uid, consent_id, revoked_at),
                }, ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)")
            except Exception as exc:
                # Two concurrent revocation requests can both observe no record.
                # The conditional put is the arbiter; the loser returns the
                # winner's durable revocation rather than surfacing a 500.
                if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise
                existing_revocation = table.get_item(
                    Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{consent_id}"},
                    ConsistentRead=True,
                ).get("Item")
                if not existing_revocation:
                    raise
                return response(200, {
                    "consentId": consent_id,
                    "state": "REVOKED",
                    "revokedAt": existing_revocation["revokedAt"],
                    "cleanupState": existing_revocation.get("cleanupState", "REQUESTED"),
                })
            return response(200, {
                "consentId": consent_id, "state": "REVOKED",
                "revokedAt": revoked_at, "cleanupState": "REQUESTED",
            })

        if method == "POST" and route == "POST /recording-sessions":
            body = parse_body(event)
            consent_id = body.get("consentId")
            speaker_type = body.get("speakerType")
            if not isinstance(consent_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", consent_id):
                return response(400, {"error": {"code": "INVALID_CONSENT_REFERENCE", "message": "A valid consent reference is required."}})
            if speaker_type not in {"own_voice", "explicitly_authorized_speaker"}:
                return response(400, {"error": {"code": "INVALID_SPEAKER_TYPE", "message": "Speaker type is not supported."}})
            if body.get("authorizationConfirmed") is not True:
                return response(403, {"error": {"code": "AUTHORIZATION_REQUIRED", "message": "Explicit authorization confirmation is required."}})
            consent = table.get_item(Key={"pk": f"USER#{uid}", "sk": f"CONSENT#{consent_id}"}, ConsistentRead=True).get("Item")
            revoked = table.get_item(Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{consent_id}"}, ConsistentRead=True).get("Item")
            if not consent or consent.get("state") != "ACTIVE" or consent.get("speakerType") != speaker_type or "recording_capture" not in consent.get("purposes", []):
                return response(403, {"error": {"code": "CONSENT_NOT_VALID", "message": "An active matching consent record for recording capture is required."}})
            if revoked:
                return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "This consent record has been revoked."}})
            session_id = str(uuid.uuid4())
            created = now()
            table.put_item(
                Item={
                    "pk": f"USER#{uid}", "sk": f"SESSION#{session_id}",
                    "entityType": "SESSION", "sessionId": session_id,
                    "state": "CREATED", "consentId": consent_id,
                    "speakerType": speaker_type, "createdAt": created,
                    "updatedAt": created,
                },
                ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)",
            )
            return response(201, {"sessionId": session_id, "state": "CREATED", "createdAt": created})

        if method == "GET" and route == "GET /recording-sessions/{sessionId}":
            session_id = path_parameters.get("sessionId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id):
                return response(400, {"error": {"code": "INVALID_SESSION_ID", "message": "Session reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
            ).get("Item")
            if not session:
                return response(404, {"error": {"code": "SESSION_NOT_FOUND", "message": "Recording session was not found."}})
            assets = []
            query_args = {
                "KeyConditionExpression": Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with("ASSET#"),
                "FilterExpression": Attr("sessionId").eq(session_id),
                "ProjectionExpression": "assetId, sessionId, segmentId, #state, contentType, expectedSizeBytes, actualSizeBytes, createdAt, updatedAt",
                "ExpressionAttributeNames": {"#state": "state"},
                "ConsistentRead": True,
            }
            while True:
                page = table.query(**query_args)
                for asset in page.get("Items", []):
                    assets.append({
                        "assetId": asset.get("assetId"),
                        "segmentId": asset.get("segmentId"),
                        "state": asset.get("state"),
                        "contentType": asset.get("contentType"),
                        "expectedSizeBytes": asset.get("expectedSizeBytes"),
                        "actualSizeBytes": asset.get("actualSizeBytes"),
                        "createdAt": asset.get("createdAt"),
                        "updatedAt": asset.get("updatedAt"),
                    })
                last_key = page.get("LastEvaluatedKey")
                if not last_key:
                    break
                query_args["ExclusiveStartKey"] = last_key
            assets.sort(key=lambda item: (item.get("createdAt") or "", item.get("assetId") or ""))
            return response(200, {
                "sessionId": session_id,
                "state": session.get("state"),
                "speakerType": session.get("speakerType"),
                "createdAt": session.get("createdAt"),
                "updatedAt": session.get("updatedAt"),
                "assets": assets,
            })

        if method == "GET" and route == "GET /recording-sessions/{sessionId}/qa":
            session_id = path_parameters.get("sessionId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id):
                return response(400, {"error": {"code": "INVALID_SESSION_ID", "message": "Session reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
            ).get("Item")
            if not session:
                return response(404, {"error": {"code": "SESSION_NOT_FOUND", "message": "Recording session was not found."}})

            assets = []
            query_args = {
                "KeyConditionExpression": Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with("ASSET#"),
                "FilterExpression": Attr("sessionId").eq(session_id),
                "ProjectionExpression": "assetId, sessionId, segmentId, #state, createdAt",
                "ExpressionAttributeNames": {"#state": "state"},
                "ConsistentRead": True,
            }
            while True:
                page = table.query(**query_args)
                assets.extend(page.get("Items", []))
                last_key = page.get("LastEvaluatedKey")
                if not last_key:
                    break
                query_args["ExclusiveStartKey"] = last_key

            by_segment = {segment_id: [] for segment_id in REQUIRED_SEGMENTS}
            for asset in assets:
                segment_id = asset.get("segmentId")
                if segment_id in by_segment:
                    by_segment[segment_id].append(asset)

            segment_results = []
            missing, pending, retake, duplicates = [], [], [], []
            completed_count = 0
            for segment_id in REQUIRED_SEGMENTS:
                segment_assets = sorted(
                    by_segment[segment_id],
                    key=lambda item: (item.get("createdAt") or "", item.get("assetId") or ""),
                )
                completed_assets = [item for item in segment_assets if item.get("state") in COMPLETED_ASSET_STATES]
                latest_asset = segment_assets[-1] if segment_assets else None
                latest_state = latest_asset.get("state") if latest_asset else None

                # A retake supersedes an older successful attempt while it is
                # pending or if it fails. Only the latest attempt determines
                # the segment's current completeness.
                if latest_state in COMPLETED_ASSET_STATES:
                    completed_count += 1
                    chosen = latest_asset
                    segment_state = "UPLOADED"
                    if len(completed_assets) > 1:
                        duplicates.append(segment_id)
                elif latest_state in PENDING_ASSET_STATES:
                    chosen = latest_asset
                    segment_state = "PENDING"
                    pending.append(segment_id)
                elif latest_state in RETAKE_ASSET_STATES:
                    chosen = latest_asset
                    segment_state = "RETAKE_REQUIRED"
                    retake.append(segment_id)
                else:
                    chosen = None
                    segment_state = "MISSING"
                    missing.append(segment_id)
                segment_results.append({
                    "segmentId": segment_id,
                    "state": segment_state,
                    "assetId": chosen.get("assetId") if chosen else None,
                })

            coverage = round(completed_count * 100 / len(REQUIRED_SEGMENTS))
            if completed_count == len(REQUIRED_SEGMENTS):
                status = "READY_FOR_AUDIO_QA"
            elif retake:
                status = "RETAKE_REQUIRED"
            elif pending:
                status = "IN_PROGRESS"
            else:
                status = "INCOMPLETE"
            return response(200, {
                "sessionId": session_id,
                "reportVersion": 1,
                "scope": "SEGMENT_COMPLETENESS_ONLY",
                "status": status,
                "coveragePercent": coverage,
                "completedSegmentCount": completed_count,
                "requiredSegmentCount": len(REQUIRED_SEGMENTS),
                "segments": segment_results,
                "missingSegmentIds": missing,
                "pendingSegmentIds": pending,
                "retakeSegmentIds": retake,
                "duplicateSegmentIds": duplicates,
                "notEvaluated": ["duration", "codec", "sample_rate", "channels", "clipping", "silence", "speech_presence", "noise_floor"],
                "generatedAt": now(),
            })

        if method == "POST" and route == "POST /recording-sessions/{sessionId}/assets":
            session_id = path_parameters.get("sessionId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id):
                return response(400, {"error": {"code": "INVALID_SESSION_ID", "message": "Session reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
            ).get("Item")
            if not session:
                return response(404, {"error": {"code": "SESSION_NOT_FOUND", "message": "Recording session was not found."}})
            revoked = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{session['consentId']}"},
                ConsistentRead=True,
            ).get("Item")
            if revoked:
                return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "This consent record has been revoked."}})
            body = parse_body(event)
            content_type = body.get("contentType")
            expected_size = body.get("expectedSizeBytes")
            segment_id = body.get("segmentId")
            if not isinstance(content_type, str) or content_type.split(";", 1)[0].strip().lower() not in ALLOWED_TYPES:
                return response(415, {"error": {"code": "UNSUPPORTED_MEDIA_TYPE", "message": "Audio media type is not supported."}})
            if not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 1 or expected_size > MAX_BYTES:
                return response(400, {"error": {"code": "INVALID_MEDIA_SIZE", "message": "Expected size must be between 1 byte and 200 MiB."}})
            if not isinstance(segment_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", segment_id):
                return response(400, {"error": {"code": "INVALID_SEGMENT_ID", "message": "Segment reference is invalid."}})

            asset_id = str(uuid.uuid4())
            object_key = build_asset_object_key(uid, session_id, asset_id)
            upload = s3.create_multipart_upload(
                Bucket=bucket, Key=object_key, ContentType=content_type,
                ServerSideEncryption="AES256",
                Metadata={"session-id": session_id, "asset-id": asset_id},
            )
            part_count = math.ceil(expected_size / PART_BYTES)
            parts = []
            try:
                for number in range(1, part_count + 1):
                    url = s3.generate_presigned_url(
                        "upload_part",
                        Params={"Bucket": bucket, "Key": object_key,
                                "UploadId": upload["UploadId"], "PartNumber": number},
                        ExpiresIn=600,
                    )
                    parts.append({"partNumber": number, "url": url})
                created = now()
                table.put_item(
                    Item={
                        "pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}",
                        "entityType": "ASSET", "assetId": asset_id,
                        "sessionId": session_id, "consentId": session["consentId"], "segmentId": segment_id,
                        **consent_asset_index_keys(uid, session["consentId"], asset_id),
                        "objectKey": object_key, "uploadId": upload["UploadId"],
                        "contentType": content_type, "expectedSizeBytes": expected_size,
                        "partCount": part_count, "state": "UPLOAD_PENDING",
                        "createdAt": created, **reconcile_asset_index_keys(asset_id, created), "expiresIn": int(datetime.now(timezone.utc).timestamp()) + 3600,
                    },
                    ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)",
                )
            except Exception:
                s3.abort_multipart_upload(Bucket=bucket, Key=object_key, UploadId=upload["UploadId"])
                raise
            return response(201, {
                "assetId": asset_id, "uploadId": upload["UploadId"],
                "partSizeBytes": PART_BYTES, "parts": parts,
                "expiresInSeconds": 600,
            })

        if method == "POST" and route == "POST /recording-sessions/{sessionId}/assets/{assetId}/resume":
            session_id = path_parameters.get("sessionId", "")
            asset_id = path_parameters.get("assetId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id) or not re.fullmatch(r"[0-9a-fA-F-]{36}", asset_id):
                return response(400, {"error": {"code": "INVALID_ASSET_REFERENCE", "message": "Asset reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"}, ConsistentRead=True,
            ).get("Item")
            asset = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"}, ConsistentRead=True,
            ).get("Item")
            if not session or not asset or asset.get("sessionId") != session_id:
                return response(404, {"error": {"code": "ASSET_NOT_FOUND", "message": "Recording asset was not found."}})
            if asset.get("state") != "UPLOAD_PENDING":
                return response(409, {"error": {"code": "UPLOAD_NOT_RESUMABLE", "message": "Only a pending multipart upload can be resumed."}})
            revoked = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{session['consentId']}"}, ConsistentRead=True,
            ).get("Item")
            if revoked:
                return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "This consent record has been revoked."}})
            uploaded = {}
            marker = 0
            try:
                while True:
                    page = s3.list_parts(
                        Bucket=bucket, Key=owned_asset_object_key(uid, asset), UploadId=asset["uploadId"],
                        PartNumberMarker=marker,
                    )
                    for part in page.get("Parts", []):
                        number = int(part.get("PartNumber", 0))
                        etag = part.get("ETag")
                        if 1 <= number <= int(asset["partCount"]) and isinstance(etag, str):
                            uploaded[number] = etag
                    if not page.get("IsTruncated"):
                        break
                    next_marker = page.get("NextPartNumberMarker")
                    if next_marker is None or int(next_marker) <= marker:
                        raise RuntimeError("S3 returned an invalid multipart part marker.")
                    marker = int(next_marker)
            except Exception as exc:
                if getattr(exc, "response", {}).get("Error", {}).get("Code") == "NoSuchUpload":
                    return response(409, {"error": {"code": "UPLOAD_EXPIRED", "message": "The multipart upload is no longer available; cancel it and create a new upload intent."}})
                raise
            missing_parts = []
            for number in range(1, int(asset["partCount"]) + 1):
                if number in uploaded:
                    continue
                url = s3.generate_presigned_url(
                    "upload_part",
                    Params={"Bucket": bucket, "Key": owned_asset_object_key(uid, asset),
                            "UploadId": asset["uploadId"], "PartNumber": number},
                    ExpiresIn=600,
                )
                missing_parts.append({"partNumber": number, "url": url})
            return response(200, {
                "assetId": asset_id,
                "partSizeBytes": PART_BYTES,
                "uploadedParts": [{"partNumber": n, "etag": uploaded[n]} for n in sorted(uploaded)],
                "missingParts": missing_parts,
                "expiresInSeconds": 600,
            })

        if method == "POST" and route == "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel":
            session_id = path_parameters.get("sessionId", "")
            asset_id = path_parameters.get("assetId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id) or not re.fullmatch(r"[0-9a-fA-F-]{36}", asset_id):
                return response(400, {"error": {"code": "INVALID_ASSET_REFERENCE", "message": "Asset reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
            ).get("Item")
            asset = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                ConsistentRead=True,
            ).get("Item")
            if not session or not asset or asset.get("sessionId") != session_id:
                return response(404, {"error": {"code": "ASSET_NOT_FOUND", "message": "Recording asset was not found."}})
            state = asset.get("state")
            if state == "CANCELED":
                return response(200, {"assetId": asset_id, "state": "CANCELED"})
            if state == "UPLOAD_PENDING":
                updated = now()
                try:
                    table.update_item(
                        Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                        UpdateExpression="SET #state = :canceling, updatedAt = :updated, GSI1PK = :reconcile_pk, GSI1SK = :reconcile_sk REMOVE expiresIn",
                        ConditionExpression="#state = :pending",
                        ExpressionAttributeNames={"#state": "state"},
                        ExpressionAttributeValues={":canceling": "CANCELING", ":pending": "UPLOAD_PENDING", ":updated": updated, **reconcile_asset_index_update_values(asset_id, updated)},
                    )
                except Exception as exc:
                    if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                        return response(409, {"error": {"code": "UPLOAD_NOT_PENDING", "message": "This upload is already completing or is no longer pending."}})
                    raise
                state = "CANCELING"
            if state != "CANCELING":
                return response(409, {"error": {"code": "UPLOAD_NOT_PENDING", "message": "Only a pending multipart upload can be canceled."}})
            try:
                s3.abort_multipart_upload(Bucket=bucket, Key=owned_asset_object_key(uid, asset), UploadId=asset["uploadId"])
            except Exception as exc:
                # A retry after S3 abort but before the DynamoDB state update is safe.
                if getattr(exc, "response", {}).get("Error", {}).get("Code") != "NoSuchUpload":
                    raise
            try:
                table.update_item(
                    Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                    UpdateExpression="SET #state = :canceled, updatedAt = :updated REMOVE expiresIn, GSI1PK, GSI1SK",
                    ConditionExpression="#state = :canceling",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":canceled": "CANCELED", ":canceling": "CANCELING", ":updated": now()},
                )
            except Exception as exc:
                if getattr(exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise
                # An overlapping cancel request may have finished first; that is still success.
                latest = table.get_item(Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"}, ConsistentRead=True).get("Item")
                if not latest or latest.get("state") != "CANCELED":
                    raise
            return response(200, {"assetId": asset_id, "state": "CANCELED"})

        if method == "POST" and route == "POST /recording-sessions/{sessionId}/assets/{assetId}/complete":
            session_id = path_parameters.get("sessionId", "")
            asset_id = path_parameters.get("assetId", "")
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", session_id) or not re.fullmatch(r"[0-9a-fA-F-]{36}", asset_id):
                return response(400, {"error": {"code": "INVALID_ASSET_REFERENCE", "message": "Asset reference is invalid."}})
            session = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
            ).get("Item")
            asset = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                ConsistentRead=True,
            ).get("Item")
            if not session or not asset or asset.get("sessionId") != session_id:
                return response(404, {"error": {"code": "ASSET_NOT_FOUND", "message": "Recording asset was not found."}})
            if asset.get("state") == "UPLOADED" and asset.get("objectVersionId"):
                revoked = table.get_item(
                    Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{session.get('consentId', '')}"},
                    ConsistentRead=True,
                ).get("Item")
                if revoked:
                    return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "This consent record has been revoked."}})
                if asset.get("inspectionDispatchState") == "QUEUED":
                    return response(202, {"assetId": asset_id, "state": "INSPECTION_QUEUED", "versionId": asset["objectVersionId"]})
                try:
                    dispatch_state = dispatch_pending_inspection(uid, session_id, asset)
                except Exception:
                    return response(503, {"error": {"code": "INSPECTION_ENQUEUE_FAILED", "message": "The upload is complete but media inspection could not be queued. Retry completion to dispatch it.", "retryable": True}})
                if dispatch_state == "BLOCKED":
                    return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "Recording consent is no longer active."}})
                if dispatch_state == "SCAN_PENDING":
                    return response(202, {"assetId": asset_id, "state": "MALWARE_SCAN_PENDING", "versionId": asset["objectVersionId"]})
                if dispatch_state == "QUARANTINED":
                    return response(202, {"assetId": asset_id, "state": "QUARANTINED", "versionId": asset["objectVersionId"]})
                if dispatch_state == "MALWARE_SCAN_REVIEW":
                    return response(202, {"assetId": asset_id, "state": "MALWARE_SCAN_REVIEW", "versionId": asset["objectVersionId"]})
                return response(202, {"assetId": asset_id, "state": "INSPECTION_QUEUED", "versionId": asset["objectVersionId"]})
            if asset.get("state") != "UPLOAD_PENDING":
                return response(409, {"error": {"code": "UPLOAD_NOT_PENDING", "message": "This upload is already completing or is no longer pending."}})
            # S3 is authoritative: never trust client-supplied ETags or part completion claims.
            uploaded = {}
            uploaded_parts = []
            marker = 0
            try:
                while True:
                    page = s3.list_parts(
                        Bucket=bucket, Key=owned_asset_object_key(uid, asset), UploadId=asset["uploadId"],
                        PartNumberMarker=marker,
                    )
                    for part in page.get("Parts", []):
                        number = int(part.get("PartNumber", 0))
                        etag = part.get("ETag")
                        if 1 <= number <= int(asset["partCount"]) and isinstance(etag, str):
                            uploaded_parts.append(part)
                            uploaded[number] = etag
                    if not page.get("IsTruncated"):
                        break
                    next_marker = page.get("NextPartNumberMarker")
                    if next_marker is None or int(next_marker) <= marker:
                        raise RuntimeError("S3 returned an invalid multipart part marker.")
                    marker = int(next_marker)
            except Exception as exc:
                if getattr(exc, "response", {}).get("Error", {}).get("Code") == "NoSuchUpload":
                    return response(409, {"error": {"code": "UPLOAD_EXPIRED", "message": "The multipart upload is no longer available."}})
                raise
            missing = [number for number in range(1, int(asset["partCount"]) + 1) if number not in uploaded]
            if missing:
                return response(409, {"error": {"code": "UPLOAD_PARTS_INCOMPLETE", "message": "One or more upload parts are missing.", "missingPartNumbers": missing}})
            normalized = [{"PartNumber": number, "ETag": uploaded[number]}
                          for number in range(1, int(asset["partCount"]) + 1)]
            updated = now()
            try:
                table.update_item(
                    Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                    UpdateExpression="SET #state = :completing, updatedAt = :updated, GSI1PK = :reconcile_pk, GSI1SK = :reconcile_sk REMOVE expiresIn",
                    ConditionExpression="#state = :pending",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":completing": "COMPLETING", ":pending": "UPLOAD_PENDING", ":updated": updated, **reconcile_asset_index_update_values(asset_id, updated)},
                )
            except Exception as exc:
                if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    return response(409, {"error": {"code": "UPLOAD_NOT_PENDING", "message": "This upload is already completing or is no longer pending."}})
                raise
            revoked = table.get_item(
                Key={"pk": f"USER#{uid}", "sk": f"REVOCATION#{session['consentId']}"},
                ConsistentRead=True,
            ).get("Item")
            if revoked:
                s3.abort_multipart_upload(Bucket=bucket, Key=owned_asset_object_key(uid, asset), UploadId=asset["uploadId"])
                table.update_item(
                    Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                    UpdateExpression="SET #state = :state, updatedAt = :updated REMOVE GSI1PK, GSI1SK",
                    ConditionExpression="#state = :completing",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":state": "CONSENT_REVOKED", ":completing": "COMPLETING", ":updated": now()},
                )
                return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "This consent record has been revoked."}})
            actual_size = sum(int(part.get("Size", 0)) for part in uploaded_parts)
            if actual_size < 1 or actual_size != int(asset["expectedSizeBytes"]) or actual_size > MAX_BYTES:
                s3.abort_multipart_upload(
                    Bucket=bucket, Key=owned_asset_object_key(uid, asset), UploadId=asset["uploadId"]
                )
                table.update_item(
                    Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                    UpdateExpression="SET #state = :state, updatedAt = :updated REMOVE GSI1PK, GSI1SK",
                    ConditionExpression="#state = :completing",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":state": "REJECTED_SIZE", ":completing": "COMPLETING", ":updated": now()},
                )
                return response(400, {"error": {"code": "MEDIA_SIZE_MISMATCH", "message": "Uploaded media size does not match the declared size."}})
            completion = s3.complete_multipart_upload(
                Bucket=bucket, Key=owned_asset_object_key(uid, asset),
                UploadId=asset["uploadId"],
                MultipartUpload={"Parts": normalized},
            )
            version_id = completion.get("VersionId") if isinstance(completion, dict) else None
            if not isinstance(version_id, str) or not version_id or version_id == "null" or len(version_id) > 1024:
                table.update_item(
                    Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                    UpdateExpression="SET #state = :state, updatedAt = :updated REMOVE GSI1PK, GSI1SK",
                    ConditionExpression="#state = :completing",
                    ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":state": "REJECTED_METADATA", ":completing": "COMPLETING", ":updated": now()},
                )
                return response(400, {"error": {"code": "MEDIA_VERSION_MISSING", "message": "The uploaded media object does not have a valid version identifier."}})
            updated = now()
            table.update_item(
                Key={"pk": f"USER#{uid}", "sk": f"ASSET#{asset_id}"},
                UpdateExpression="SET #state = :state, actualSizeBytes = :size, objectVersionId = :version_id, inspectionDispatchState = :dispatch_pending, updatedAt = :updated, GSI1PK = :reconcile_pk, GSI1SK = :reconcile_sk REMOVE expiresIn",
                ConditionExpression="#state = :completing",
                ExpressionAttributeNames={"#state": "state"},
                ExpressionAttributeValues={":state": "UPLOADED", ":completing": "COMPLETING", ":size": actual_size, ":version_id": version_id, ":dispatch_pending": "PENDING", ":updated": updated, **reconcile_asset_index_update_values(asset_id, updated)},
            )
            try:
                asset["objectVersionId"] = version_id
                asset["inspectionDispatchState"] = "PENDING"
                dispatch_state = dispatch_pending_inspection(uid, session_id, asset)
                if dispatch_state == "BLOCKED":
                    return response(403, {"error": {"code": "CONSENT_REVOKED", "message": "Recording consent is no longer active."}})
                if dispatch_state == "SCAN_PENDING":
                    return response(202, {"assetId": asset_id, "state": "MALWARE_SCAN_PENDING", "versionId": version_id})
                if dispatch_state == "QUARANTINED":
                    return response(202, {"assetId": asset_id, "state": "QUARANTINED", "versionId": version_id})
                if dispatch_state == "MALWARE_SCAN_REVIEW":
                    return response(202, {"assetId": asset_id, "state": "MALWARE_SCAN_REVIEW", "versionId": version_id})
            except Exception:
                return response(503, {"error": {"code": "INSPECTION_ENQUEUE_FAILED", "message": "The upload is complete but media inspection could not be queued. Retry completion to dispatch it.", "retryable": True}})
            return response(202, {"assetId": asset_id, "state": "INSPECTION_QUEUED", "sizeBytes": actual_size, "versionId": version_id})

        return response(404, {"error": {"code": "NOT_FOUND", "message": "Route was not found."}})
    except PermissionError:
        return response(401, {"error": {"code": "UNAUTHENTICATED", "message": "A valid authenticated user is required."}})
    except ValueError as exc:
        return response(400, {"error": {"code": "INVALID_REQUEST", "message": str(exc)}})
    except Exception:
        print(json.dumps({"level": "ERROR", "message": "request_failed", "requestId": getattr(context, "aws_request_id", "unknown")}))
        return response(500, {"error": {"code": "INTERNAL_ERROR", "message": "The request could not be completed.", "retryable": True}})
