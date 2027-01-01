"""Resumable, dry-run-first backfill for the owner-scoped consent-to-assets GSI2.

The tool derives consent ownership from each asset's session record. It only
writes consentId/GSI2PK/GSI2SK, never changes lifecycle state or S3 objects.
"""
import argparse
import json
import os
import re
import sys

OWNER_RE = re.compile(r"^[A-Za-z0-9-]{1,128}$")
UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def desired_consent_index(item, consent_id):
    """Return the owner-scoped GSI2 key pair after validating all identifiers."""
    pk = item.get("pk")
    asset_id = item.get("assetId")
    if not isinstance(pk, str) or not pk.startswith("USER#"):
        raise ValueError("Asset owner partition is invalid.")
    owner_id = pk[len("USER#"):]
    if not OWNER_RE.fullmatch(owner_id):
        raise ValueError("Asset owner identifier is invalid.")
    if not isinstance(asset_id, str) or not UUID_RE.fullmatch(asset_id):
        raise ValueError("Asset identifier is invalid.")
    if not isinstance(consent_id, str) or not UUID_RE.fullmatch(consent_id):
        raise ValueError("Session consent identifier is missing or invalid.")
    return {
        "consentId": consent_id,
        "GSI2PK": f"USER#{owner_id}#CONSENT#{consent_id}",
        "GSI2SK": f"ASSET#{asset_id}",
    }


def build_update_request(item, desired):
    """Build a conditional update so concurrent asset changes win."""
    if (
        item.get("consentId") == desired["consentId"]
        and item.get("GSI2PK") == desired["GSI2PK"]
        and item.get("GSI2SK") == desired["GSI2SK"]
    ):
        return None

    values = {
        ":asset_type": "ASSET",
        ":session_id": item["sessionId"],
        ":asset_id": item["assetId"],
        ":consent_id": desired["consentId"],
        ":gsi2pk": desired["GSI2PK"],
        ":gsi2sk": desired["GSI2SK"],
    }
    condition = (
        "#entity_type = :asset_type AND sessionId = :session_id "
        "AND assetId = :asset_id"
    )
    if item.get("consentId") is None:
        condition += " AND attribute_not_exists(consentId)"
    else:
        condition += " AND consentId = :existing_consent_id"
        values[":existing_consent_id"] = item["consentId"]

    return {
        "UpdateExpression": "SET consentId = :consent_id, GSI2PK = :gsi2pk, GSI2SK = :gsi2sk",
        "ConditionExpression": condition,
        "ExpressionAttributeNames": {"#entity_type": "entityType"},
        "ExpressionAttributeValues": values,
    }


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
    evaluated = scanned = planned = written = unchanged = raced = failed = 0
    next_start_key = start_key
    stop_on_error = False

    while evaluated < args.max_items:
        scan_args = {
            "FilterExpression": Attr("entityType").eq("ASSET"),
            "ProjectionExpression": "pk, sk, entityType, assetId, sessionId, consentId, GSI2PK, GSI2SK",
            "Limit": min(args.page_size, args.max_items - evaluated),
        }
        if next_start_key:
            scan_args["ExclusiveStartKey"] = next_start_key
        page = table.scan(**scan_args)
        items = page.get("Items", [])
        evaluated += page.get("ScannedCount", len(items))
        page_start_key = next_start_key

        for asset in items:
            scanned += 1
            try:
                if asset.get("entityType") != "ASSET":
                    continue
                session_id = asset.get("sessionId")
                if not isinstance(session_id, str) or not UUID_RE.fullmatch(session_id):
                    raise ValueError("Asset session identifier is missing or invalid.")
                session = table.get_item(
                    Key={"pk": asset["pk"], "sk": f"SESSION#{session_id}"},
                    ConsistentRead=True,
                ).get("Item")
                if not session:
                    raise ValueError("Asset session record is missing.")
                consent_id = session.get("consentId")
                desired = desired_consent_index(asset, consent_id)
                if asset.get("consentId") not in (None, consent_id):
                    raise ValueError("Asset consentId differs from its session consentId.")
                request = build_update_request(asset, desired)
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
                table.update_item(Key={"pk": asset["pk"], "sk": asset["sk"]}, **request)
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
