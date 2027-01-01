"""Read-only parity audit for the sparse reconciliation GSI1 index.

The tool compares lifecycle-derived expected membership from a table scan with
actual GSI1 query results. It never writes or changes reconciliation behavior.
"""
import argparse
import json
import os
import sys

from reconciliation_index_backfill import desired_index_keys


PARTITIONS = ("RECONCILE#ASSET", "RECONCILE#REVOCATION")


def compare_candidates(expected_items, actual_items):
    """Compare complete expected and actual maps keyed by DynamoDB primary key."""
    expected = {(item["pk"], item["sk"]): item for item in expected_items}
    actual = {(item["pk"], item["sk"]): item for item in actual_items}
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted(set(actual) - set(expected))
    key_mismatches = sorted(
        key for key in set(expected) & set(actual)
        if (
            expected[key].get("GSI1PK") != actual[key].get("GSI1PK")
            or expected[key].get("GSI1SK") != actual[key].get("GSI1SK")
        )
    )
    return {
        "expected_count": len(expected),
        "actual_count": len(actual),
        "missing_count": len(missing),
        "unexpected_count": len(unexpected),
        "key_mismatch_count": len(key_mismatches),
        "missing_sample": missing[:20],
        "unexpected_sample": unexpected[:20],
        "key_mismatch_sample": key_mismatches[:20],
    }


def _capacity_units(response):
    return float(response.get("ConsumedCapacity", {}).get("CapacityUnits", 0) or 0)


def scan_expected(table, page_size, max_pages):
    expected = []
    malformed = []
    capacity_units = 0.0
    pages = 0
    start_key = None
    while pages < max_pages:
        request = {
            "FilterExpression": __import__("boto3").dynamodb.conditions.Attr("entityType").is_in(
                ["ASSET", "CONSENT_REVOCATION"]
            ),
            "ProjectionExpression": "pk, sk, entityType, assetId, consentId, #state, inspectionDispatchState, createdAt, updatedAt, revokedAt, cleanupState, cleanupUpdatedAt",
            "ExpressionAttributeNames": {"#state": "state"},
            "Limit": page_size,
            "ReturnConsumedCapacity": "TOTAL",
        }
        if start_key:
            request["ExclusiveStartKey"] = start_key
        response = table.scan(**request)
        pages += 1
        capacity_units += _capacity_units(response)
        for item in response.get("Items", []):
            try:
                keys = desired_index_keys(item)
            except (KeyError, TypeError, ValueError) as exc:
                malformed.append({
                    "pk": item.get("pk"),
                    "sk": item.get("sk"),
                    "error": str(exc),
                })
                continue
            if keys is not None:
                expected.append({"pk": item["pk"], "sk": item["sk"], **keys})
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            break
    return {
        "items": expected,
        "malformed": malformed,
        "pages": pages,
        "capacity_units": capacity_units,
        "complete": not bool(start_key),
    }


def query_actual(table, page_size, max_pages):
    actual = []
    capacity_units = 0.0
    pages_by_partition = {}
    complete_by_partition = {}
    from boto3.dynamodb.conditions import Key

    for partition in PARTITIONS:
        start_key = None
        pages = 0
        while pages < max_pages:
            request = {
                "IndexName": "GSI1ReconciliationWork",
                "KeyConditionExpression": Key("GSI1PK").eq(partition),
                "ProjectionExpression": "pk, sk, GSI1PK, GSI1SK",
                "Limit": page_size,
                "ReturnConsumedCapacity": "TOTAL",
            }
            if start_key:
                request["ExclusiveStartKey"] = start_key
            response = table.query(**request)
            pages += 1
            capacity_units += _capacity_units(response)
            actual.extend(response.get("Items", []))
            start_key = response.get("LastEvaluatedKey")
            if not start_key:
                break
        pages_by_partition[partition] = pages
        complete_by_partition[partition] = not bool(start_key)

    return {
        "items": actual,
        "pages_by_partition": pages_by_partition,
        "capacity_units": capacity_units,
        "complete": all(complete_by_partition.values()),
        "complete_by_partition": complete_by_partition,
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table-name", default=os.environ.get("TABLE_NAME"))
    parser.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=10, help="Maximum pages per scan/query; incomplete runs make no parity claim.")
    args = parser.parse_args(argv)
    if not args.table_name:
        parser.error("--table-name or TABLE_NAME is required.")
    if not 1 <= args.page_size <= 1000:
        parser.error("--page-size must be between 1 and 1000.")
    if args.max_pages < 1:
        parser.error("--max-pages must be positive.")
    return args


def main(argv=None):
    args = parse_args(argv)
    import boto3
    from boto3.dynamodb.conditions import Attr

    # Resolve Attr from boto3 after dependencies are available in the runtime.
    global scan_expected
    original_scan_expected = scan_expected

    def scan_with_attr(table, page_size, max_pages):
        expected = []
        malformed = []
        capacity_units = 0.0
        pages = 0
        start_key = None
        while pages < max_pages:
            request = {
                "FilterExpression": Attr("entityType").is_in(["ASSET", "CONSENT_REVOCATION"]),
                "ProjectionExpression": "pk, sk, entityType, assetId, consentId, #state, inspectionDispatchState, createdAt, updatedAt, revokedAt, cleanupState, cleanupUpdatedAt",
                "ExpressionAttributeNames": {"#state": "state"},
                "Limit": page_size,
                "ReturnConsumedCapacity": "TOTAL",
            }
            if start_key:
                request["ExclusiveStartKey"] = start_key
            response = table.scan(**request)
            pages += 1
            capacity_units += _capacity_units(response)
            for item in response.get("Items", []):
                try:
                    keys = desired_index_keys(item)
                except (KeyError, TypeError, ValueError) as exc:
                    malformed.append({"pk": item.get("pk"), "sk": item.get("sk"), "error": str(exc)})
                    continue
                if keys is not None:
                    expected.append({"pk": item["pk"], "sk": item["sk"], **keys})
            start_key = response.get("LastEvaluatedKey")
            if not start_key:
                break
        return {
            "items": expected,
            "malformed": malformed,
            "pages": pages,
            "capacity_units": capacity_units,
            "complete": not bool(start_key),
        }

    resource_args = {"region_name": args.region} if args.region else {}
    table = boto3.resource("dynamodb", **resource_args).Table(args.table_name)
    expected_result = scan_with_attr(table, args.page_size, args.max_pages)
    actual_result = query_actual(table, args.page_size, args.max_pages)
    complete = expected_result["complete"] and actual_result["complete"]
    report = {
        "mode": "read-only-shadow-audit",
        "complete": complete,
        "parity": "NOT_EVALUATED_INCOMPLETE" if not complete else None,
        "scan": {
            "pages": expected_result["pages"],
            "expected_candidates": len(expected_result["items"]),
            "capacity_units": expected_result["capacity_units"],
            "complete": expected_result["complete"],
        },
        "index": {
            "pages_by_partition": actual_result["pages_by_partition"],
            "actual_candidates": len(actual_result["items"]),
            "capacity_units": actual_result["capacity_units"],
            "complete": actual_result["complete"],
        },
        "malformed_records": expected_result["malformed"][:20],
        "malformed_count": len(expected_result["malformed"]),
    }
    if complete and not expected_result["malformed"]:
        comparison = compare_candidates(expected_result["items"], actual_result["items"])
        report["comparison"] = comparison
        report["parity"] = (
            "PASS"
            if not any(comparison[key] for key in (
                "missing_count", "unexpected_count", "key_mismatch_count"
            ))
            else "MISMATCH"
        )
    elif complete:
        report["parity"] = "NOT_EVALUATED_MALFORMED_RECORDS"
    print(json.dumps(report, sort_keys=True))
    if expected_result["malformed"]:
        return 1
    if not complete:
        return 2
    return 0 if report["parity"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
