"""Strict, versioned contract for queued media-inspection work.

This module validates message shape and resource identity only. It does not
authorize a job or inspect media bytes; the eventual worker must re-read the
DynamoDB asset/session/consent records and verify the S3 object version.
"""
import json
import re
from dataclasses import dataclass
from typing import Any

try:
    from .app import build_asset_object_key
except ImportError:  # direct module import in the existing unittest harness
    from app import build_asset_object_key


class InvalidInspectionJob(ValueError):
    """Raised when an untrusted queue message violates the inspection contract."""


@dataclass(frozen=True)
class InspectionJob:
    schema_version: int
    event_id: str
    owner_id: str
    session_id: str
    asset_id: str
    bucket: str
    object_key: str
    version_id: str


_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_REQUIRED_FIELDS = {
    "schemaVersion",
    "eventId",
    "ownerId",
    "sessionId",
    "assetId",
    "bucket",
    "objectKey",
    "versionId",
}


def parse_inspection_job(payload: Any, expected_bucket: str) -> InspectionJob:
    """Validate a queue payload without treating message fields as authorization."""
    if not isinstance(payload, dict):
        raise InvalidInspectionJob("Inspection job must be a JSON object.")
    if set(payload) != _REQUIRED_FIELDS:
        raise InvalidInspectionJob("Inspection job fields do not match schema version 1.")
    version = payload.get("schemaVersion")
    if isinstance(version, bool) or version != 1 or not isinstance(version, int):
        raise InvalidInspectionJob("Unsupported inspection job schema version.")
    if not isinstance(expected_bucket, str) or not expected_bucket:
        raise InvalidInspectionJob("Expected media bucket is not configured.")

    string_limits = {
        "eventId": 128,
        "ownerId": 128,
        "sessionId": 36,
        "assetId": 36,
        "bucket": 255,
        "objectKey": 512,
        "versionId": 1024,
    }
    for field, maximum in string_limits.items():
        value = payload.get(field)
        if not isinstance(value, str) or not value or len(value) > maximum:
            raise InvalidInspectionJob(f"Invalid inspection job field: {field}.")

    if not _EVENT_ID_RE.fullmatch(payload["eventId"]):
        raise InvalidInspectionJob("Inspection job event ID contains unsupported characters.")
    if payload["bucket"] != expected_bucket:
        raise InvalidInspectionJob("Inspection job references an unexpected bucket.")

    try:
        expected_key = build_asset_object_key(
            payload["ownerId"], payload["sessionId"], payload["assetId"]
        )
    except ValueError as exc:
        raise InvalidInspectionJob("Inspection job resource identifiers are invalid.") from exc
    if payload["objectKey"] != expected_key:
        raise InvalidInspectionJob("Inspection job object key does not match its owner and resource IDs.")

    return InspectionJob(
        schema_version=version,
        event_id=payload["eventId"],
        owner_id=payload["ownerId"],
        session_id=payload["sessionId"],
        asset_id=payload["assetId"],
        bucket=payload["bucket"],
        object_key=payload["objectKey"],
        version_id=payload["versionId"],
    )


def parse_sqs_record(record: Any, expected_bucket: str) -> InspectionJob:
    """Parse one SQS record whose body contains the versioned job JSON."""
    if not isinstance(record, dict) or not isinstance(record.get("body"), str):
        raise InvalidInspectionJob("SQS record body is missing.")
    try:
        payload = json.loads(record["body"])
    except (TypeError, ValueError) as exc:
        raise InvalidInspectionJob("SQS record body is not valid JSON.") from exc
    return parse_inspection_job(payload, expected_bucket)


def parse_sqs_event(event: Any, expected_bucket: str) -> tuple[InspectionJob, ...]:
    """Validate every record in a batch before any worker side effect is allowed."""
    if not isinstance(event, dict) or not isinstance(event.get("Records"), list):
        raise InvalidInspectionJob("SQS event Records must be a list.")
    records = event["Records"]
    if not records:
        raise InvalidInspectionJob("SQS event must contain at least one record.")
    return tuple(parse_sqs_record(record, expected_bucket) for record in records)
