"""Resumable, dry-run-first backfill for sparse reconciliation GSI1 keys.

This utility only writes GSI1PK/GSI1SK. It never changes asset or consent
lifecycle state, and it does not switch the reconciler away from table scans.
"""
import argparse
import json
import os
import sys
from datetime import datetime


ACTIVE_ASSET_STATES = {"UPLOAD_PENDING", "CANCELING", "COMPLETING"}
REVOCATION_STATES = {"REQUESTED", "PROCESSING", "MANUAL_REVIEW"}


def _timestamp(value):
    if not isinstance(value, str) or not value:
        raise ValueError("A reconciliation timestamp is missing.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("A reconciliation timestamp must include a timezone.")
    return value


def desired_index_keys(item):
    """Return the desired GSI1 key pair, or None when the record is not work."""
    entity_type = item.get("entityType")
    if entity_type == "ASSET":
        state = item.get("state")
        active = state in ACTIVE_ASSET_STATES or (
            state == "UPLOADED" and item.get("inspectionDispatchState") == "PENDING"
        )
        if not active:
            return None
        asset_id = item.get("assetId")
        if not isinstance(asset_id, str) or not asset_id:
            raise ValueError("An active asset has no valid assetId.")
        timestamp = _timestamp(item.get("updatedAt") or item.get("createdAt"))
        return {
            "GSI1PK": "RECONCILE#ASSET",
            "GSI1SK": f"{timestamp}#{asset_id}",
        }

    if entity_type == "CONSENT_REVOCATION":
        cleanup_state = item.get("cleanupState", "REQUESTED")
        if cleanup_state not in REVOCATION_STATES:
            return None
        owner_partition = item.get("pk")
        if not isinstance(owner_partition, str) or not owner_partition.startswith("USER#"):
            raise ValueError("A revocation record has an invalid owner partition.")
        owner_id = owner_partition[len("USER#"):]
        consent_id = item.get("consentId")
        if not isinstance(consent_id, str) or not consent_id:
            raise ValueError("A revocation record has no consentId.")
        timestamp = _timestamp(item.get("cleanupUpdatedAt") or item.get("revokedAt"))
        return {
            "GSI1PK": "RECONCILE#REVOCATION",
            "GSI1SK": f"{timestamp}#{owner_id}#{consent_id}",
        }

    return None


def build_update_request(item, desired):
    """Build a conditional update so a concurrent state transition wins."""
    if desired is None:
        if not item.get("GSI1PK") and not item.get("GSI1SK"):
            return None
        expression = "REMOVE GSI1PK, GSI1SK"
        values = {}
    else:
        if item.get("GSI1PK") == desired["GSI1PK"] and item.get("GSI1SK") == desired["GSI1SK"]:
            return None
        expression = "SET GSI1PK = :gsi1pk, GSI1SK = :gsi1sk"
        values = {":gsi1pk": desired["GSI1PK"], ":gsi1sk": desired["GSI1SK"]}

    condition_names = {}
    condition_values = {":entity_type": item["entityType"]}
    condition = "entityType = :entity_type"
    if item["entityType"] == "ASSET":
        condition_names["#state"] = "state"
        condition += " AND #state = :state"
        condition_values[":state"] = item.get("state")
        if item.get("state") == "UPLOADED":
            condition += " AND inspectionDispatchState = :dispatch_state"
            condition_values[":dispatch_state"] = item.get("inspectionDispatchState")
        version_field = "updatedAt" if item.get("updatedAt") else "createdAt"
        if item.get(version_field) is not None:
            condition += f" AND {version_field} = :record_timestamp"
            condition_values[":record_timestamp"] = item[version_field]
    else:
        condition += " AND consentId = :consent_id AND revokedAt = :revoked_at"
        condition_values[":consent_id"] = item.get("consentId")
        condition_values[":revoked_at"] = item.get("revokedAt")
        if "cleanupState" in item:
            condition += " AND cleanupState = :cleanup_state"
            condition_values[":cleanup_state"] = item["cleanupState"]
        else:
            condition += " AND attribute_not_exists(cleanupState)"

    request = {
        "UpdateExpression": expression,
        "ConditionExpression": condition,
        "ExpressionAttributeValues": {**condition_values, **values},
    }
    if condition_names:
        request["ExpressionAttributeNames"] = condition_names
    return request


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table-name", default=os.environ.get("TABLE_NAME"))
    parser.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-items", type=int, default=1000)
    parser.add_argument("--resume-from", help="JSON DynamoDB ExclusiveStartKey from a prior run.")
    parser.add_argument("--apply", action="store_true", help="Write index keys. Without this flag, run in dry-run mode.")
    args = parser.parse_args(argv)
    if not args.table_name:
        parser.error("--table-name or TABLE_NAME is required.")
    if not 1 <= args.page_size <= 1000:
        parser.error("--page-size must be between 1 and 1000.")
    if args.max_items < 1:
        parser.error("--max-items must be positive.")
    if args.resume_from:
        try:
            args.resume_from = json.loads(args.resume_from)
            if not isinstance(args.resume_from, dict):
                raise ValueError
        except ValueError:
            parser.error("--resume-from must be a JSON object.")
    return args


def main(argv=None):
    args = parse_args(argv)
    import boto3
    from boto3.dynamodb.conditions import Attr

    resource_args = {"region_name": args.region} if args.region else {}
    table = boto3.resource("dynamodb", **resource_args).Table(args.table_name)
    start_key = args.resume_from
    scanned = evaluated = planned = written = unchanged = raced = failed = 0
    next_start_key = start_key
    stop_on_error = False

    while evaluated < args.max_items:
        scan_args = {
            "FilterExpression": Attr("entityType").is_in(["ASSET", "CONSENT_REVOCATION"]),
            "ProjectionExpression": "pk, sk, entityType, assetId, consentId, #state, inspectionDispatchState, createdAt, updatedAt, revokedAt, cleanupState, cleanupUpdatedAt, GSI1PK, GSI1SK",
            "ExpressionAttributeNames": {"#state": "state"},
            "Limit": min(args.page_size, args.max_items - evaluated),
        }
        if next_start_key:
            scan_args["ExclusiveStartKey"] = next_start_key
        page = table.scan(**scan_args)
        items = page.get("Items", [])
        evaluated += page.get("ScannedCount", len(items))
        page_start_key = next_start_key
        for item in items:
            scanned += 1
            try:
                desired = desired_index_keys(item)
                request = build_update_request(item, desired)
            except (KeyError, TypeError, ValueError):
                failed += 1
                stop_on_error = True
                break
            if request is None:
                unchanged += 1
                continue
            planned += 1
            if not args.apply:
                continue
            try:
                table.update_item(
                    Key={"pk": item["pk"], "sk": item["sk"]},
                    **request,
                )
                written += 1
            except Exception as exc:
                code = getattr(exc, "response", {}).get("Error", {}).get("Code")
                if code == "ConditionalCheckFailedException":
                    raced += 1
                    continue
                failed += 1
                stop_on_error = True
                break

        if stop_on_error:
            next_start_key = page_start_key
            break
        next_start_key = page.get("LastEvaluatedKey")
        if not next_start_key or evaluated >= args.max_items:
            break

    print(json.dumps({
        "mode": "apply" if args.apply else "dry-run",
        "scanned": scanned,
        "evaluated": evaluated,
        "planned": planned,
        "written": written,
        "unchanged": unchanged,
        "concurrent_changes_skipped": raced,
        "failed": failed,
        "next_start_key": next_start_key,
    }, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
