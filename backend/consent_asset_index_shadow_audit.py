"""Read-only parity audit for the owner-scoped consent-to-assets GSI2.

Every ASSET record is considered, including legacy and terminal assets. The
expected consent association is derived from its session using a strongly
consistent base-table read; no records are written or lifecycle states changed.
"""
import argparse
import json
import os
import re
import sys

from boto3.dynamodb.conditions import Attr, Key

OWNER_RE = re.compile(r"^[A-Za-z0-9-]{1,128}$")
UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
INDEX_NAME = "GSI2ConsentAssets"


def expected_index_entry(asset, session):
    """Validate owner/session consent relationship and return expected GSI2 keys."""
    pk = asset.get("pk")
    asset_id = asset.get("assetId")
    session_id = asset.get("sessionId")
    if not isinstance(pk, str) or not pk.startswith("USER#"):
        raise ValueError("invalid asset owner partition")
    owner_id = pk[len("USER#"):]
    if not OWNER_RE.fullmatch(owner_id):
        raise ValueError("invalid asset owner identifier")
    if not isinstance(asset_id, str) or not UUID_RE.fullmatch(asset_id):
        raise ValueError("invalid asset identifier")
    if not isinstance(session_id, str) or not UUID_RE.fullmatch(session_id):
        raise ValueError("invalid asset session identifier")
    if not isinstance(session, dict):
        raise ValueError("asset session record is missing")
    if session.get("entityType") != "SESSION":
        raise ValueError("referenced record is not a session")
    consent_id = session.get("consentId")
    if not isinstance(consent_id, str) or not UUID_RE.fullmatch(consent_id):
        raise ValueError("session consent identifier is missing or invalid")
    if asset.get("consentId") not in (None, consent_id):
        raise ValueError("asset consentId differs from session consentId")
    return {
        "pk": pk,
        "sk": asset.get("sk"),
        "GSI2PK": f"USER#{owner_id}#CONSENT#{consent_id}",
        "GSI2SK": f"ASSET#{asset_id}",
    }


def compare_entries(expected_items, actual_items):
    """Compare GSI2 membership and exact index key values by base-table key."""
    expected = {(item["pk"], item["sk"]): item for item in expected_items}
    actual = {(item["pk"], item["sk"]): item for item in actual_items}
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted(set(actual) - set(expected))
    wrong_keys = sorted(
        key for key in set(expected) & set(actual)
        if expected[key].get("GSI2PK") != actual[key].get("GSI2PK")
        or expected[key].get("GSI2SK") != actual[key].get("GSI2SK")
    )
    return {
        "expected_count": len(expected),
        "actual_count": len(actual),
        "missing_count": len(missing),
        "unexpected_count": len(unexpected),
        "wrong_key_count": len(wrong_keys),
        "missing_sample": missing[:20],
        "unexpected_sample": unexpected[:20],
        "wrong_key_sample": wrong_keys[:20],
    }


def capacity_units(response):
    return float(response.get("ConsumedCapacity", {}).get("CapacityUnits", 0) or 0)


def scan_assets(table, page_size, max_pages):
    assets = []
    capacity = 0.0
    pages = 0
    start_key = None
    while pages < max_pages:
        request = {
            "FilterExpression": Attr("entityType").eq("ASSET"),
            "ProjectionExpression": "pk, sk, entityType, assetId, sessionId, consentId, GSI2PK, GSI2SK",
            "Limit": page_size,
            "ReturnConsumedCapacity": "TOTAL",
        }
        if start_key:
            request["ExclusiveStartKey"] = start_key
        response = table.scan(**request)
        pages += 1
        capacity += capacity_units(response)
        assets.extend(response.get("Items", []))
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            break
    return {"items": assets, "pages": pages, "capacity_units": capacity, "complete": not bool(start_key)}


def read_expected(table, assets):
    expected = []
    malformed = []
    partitions = set()
    capacity = 0.0
    for asset in assets:
        try:
            session_id = asset["sessionId"]
            if not isinstance(session_id, str) or not UUID_RE.fullmatch(session_id):
                raise ValueError("invalid asset session identifier")
            response = table.get_item(
                Key={"pk": asset["pk"], "sk": f"SESSION#{session_id}"},
                ConsistentRead=True,
                ReturnConsumedCapacity="TOTAL",
            )
            capacity += capacity_units(response)
            entry = expected_index_entry(asset, response.get("Item"))
            expected.append(entry)
            partitions.add(entry["GSI2PK"])
            # Query any existing partition too, so stale/wrong memberships are visible.
            if isinstance(asset.get("GSI2PK"), str) and asset["GSI2PK"].startswith("USER#"):
                partitions.add(asset["GSI2PK"])
        except (KeyError, TypeError, ValueError) as exc:
            malformed.append({"pk": asset.get("pk"), "sk": asset.get("sk"), "error": str(exc)})
    return {"items": expected, "malformed": malformed, "partitions": sorted(partitions), "capacity_units": capacity}


def query_index(table, partitions, page_size, max_pages):
    actual = []
    capacity = 0.0
    pages_by_partition = {}
    complete_by_partition = {}
    for partition in partitions:
        start_key = None
        pages = 0
        while pages < max_pages:
            request = {
                "IndexName": INDEX_NAME,
                "KeyConditionExpression": Key("GSI2PK").eq(partition),
                "ProjectionExpression": "pk, sk, GSI2PK, GSI2SK",
                "Limit": page_size,
                "ReturnConsumedCapacity": "TOTAL",
            }
            if start_key:
                request["ExclusiveStartKey"] = start_key
            response = table.query(**request)
            pages += 1
            capacity += capacity_units(response)
            actual.extend(response.get("Items", []))
            start_key = response.get("LastEvaluatedKey")
            if not start_key:
                break
        pages_by_partition[partition] = pages
        complete_by_partition[partition] = not bool(start_key)
    return {
        "items": actual,
        "pages_by_partition": pages_by_partition,
        "capacity_units": capacity,
        "complete": all(complete_by_partition.values()),
        "complete_by_partition": complete_by_partition,
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table-name", default=os.environ.get("TABLE_NAME"))
    parser.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=10, help="Maximum pages per scan or index partition.")
    parser.add_argument("--max-index-partitions", type=int, default=1000, help="Hard cap on distinct GSI2 partition queries.")
    args = parser.parse_args(argv)
    if not args.table_name:
        parser.error("--table-name or TABLE_NAME is required.")
    if not 1 <= args.page_size <= 1000:
        parser.error("--page-size must be between 1 and 1000.")
    if args.max_pages < 1 or args.max_index_partitions < 1:
        parser.error("--max-pages and --max-index-partitions must be positive.")
    return args


def main(argv=None):
    args = parse_args(argv)
    import boto3

    resource_args = {"region_name": args.region} if args.region else {}
    table = boto3.resource("dynamodb", **resource_args).Table(args.table_name)
    scan = scan_assets(table, args.page_size, args.max_pages)
    expected = read_expected(table, scan["items"])
    partitions = expected["partitions"]
    partition_cap_reached = len(partitions) > args.max_index_partitions
    if partition_cap_reached:
        partitions = partitions[:args.max_index_partitions]
    actual = query_index(table, partitions, args.page_size, args.max_pages)
    complete = scan["complete"] and actual["complete"] and not partition_cap_reached
    report = {
        "mode": "read-only-shadow-audit",
        "index": INDEX_NAME,
        "complete": complete,
        "scan": {"pages": scan["pages"], "assets": len(scan["items"]), "capacity_units": scan["capacity_units"], "complete": scan["complete"]},
        "session_lookups": {"count": len(scan["items"]), "capacity_units": expected["capacity_units"]},
        "index_queries": {"partition_count": len(partitions), "pages_by_partition": actual["pages_by_partition"], "capacity_units": actual["capacity_units"], "complete": actual["complete"]},
        "partition_cap_reached": partition_cap_reached,
        "malformed_count": len(expected["malformed"]),
        "malformed_sample": expected["malformed"][:20],
    }
    if not complete:
        report["parity"] = "NOT_EVALUATED_INCOMPLETE"
    elif expected["malformed"]:
        report["parity"] = "NOT_EVALUATED_MALFORMED_RECORDS"
    else:
        comparison = compare_entries(expected["items"], actual["items"])
        report["comparison"] = comparison
        report["parity"] = "PASS" if not any(comparison[k] for k in ("missing_count", "unexpected_count", "wrong_key_count")) else "MISMATCH"
    print(json.dumps(report, sort_keys=True))
    return 0 if report["parity"] == "PASS" else (2 if not complete else 1)


if __name__ == "__main__":
    sys.exit(main())
