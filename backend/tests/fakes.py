"""In-memory stand-ins for DynamoDB and S3 so lifecycle tests run without AWS."""
import copy, json, os, sys

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("TABLE_NAME", "voice-studio-test-table")
os.environ.setdefault("MEDIA_BUCKET", "voice-studio-test-bucket")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

SESSION = "11111111-1111-1111-1111-111111111111"
OTHER_SESSION = "22222222-2222-2222-2222-222222222222"
ASSET = "33333333-3333-3333-3333-333333333333"
CONSENT = "44444444-4444-4444-4444-444444444444"


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeTable:
    """Supports the DynamoDB operations used by app.py, including conditional state transitions."""
    def __init__(self, *items):
        self.items = {(i["pk"], i["sk"]): copy.deepcopy(i) for i in items}
        self.fail_updates = []  # exceptions to raise on the next update_item calls (None = succeed)
        self.pages = None
        self.queries = []

    def put_item(self, Item, **_):
        key = (Item["pk"], Item["sk"])
        if key in self.items:
            raise ClientError("ConditionalCheckFailedException")
        self.items[key] = copy.deepcopy(Item)

    def get_item(self, Key, **_):
        item = self.items.get((Key["pk"], Key["sk"]))
        return {"Item": copy.deepcopy(item)} if item else {}

    def update_item(self, Key, ConditionExpression, ExpressionAttributeValues, **_):
        if self.fail_updates:
            error = self.fail_updates.pop(0)
            if error:
                raise error
        item = self.items.get((Key["pk"], Key["sk"]))
        condition_field = ConditionExpression.split("=", 1)[0].strip()
        condition_field = _.get("ExpressionAttributeNames", {}).get(condition_field, condition_field)
        expected_name = ConditionExpression.split("= ", 1)[1].split()[0]
        expected = ExpressionAttributeValues[expected_name]
        if not item or item.get(condition_field) != expected:
            raise ClientError("ConditionalCheckFailedException")
        for state_key in (":target", ":target_state", ":state", ":revoked", ":canceled", ":canceling", ":completing"):
            if state_key in ExpressionAttributeValues:
                item["state"] = ExpressionAttributeValues[state_key]
                break
        if ":updated" in ExpressionAttributeValues:
            item["updatedAt"] = ExpressionAttributeValues[":updated"]
        if ":size" in ExpressionAttributeValues:
            item["actualSizeBytes"] = ExpressionAttributeValues[":size"]
        if ":version_id" in ExpressionAttributeValues:
            item["objectVersionId"] = ExpressionAttributeValues[":version_id"]
        if ":dispatch_pending" in ExpressionAttributeValues:
            item["inspectionDispatchState"] = ExpressionAttributeValues[":dispatch_pending"]
        if ":queued" in ExpressionAttributeValues:
            item["inspectionDispatchState"] = ExpressionAttributeValues[":queued"]
        if ":blocked" in ExpressionAttributeValues:
            item["inspectionDispatchState"] = ExpressionAttributeValues[":blocked"]
        if ":cleanup_state" in ExpressionAttributeValues:
            item["consentCleanupState"] = ExpressionAttributeValues[":cleanup_state"]
        if ":cleanup_status" in ExpressionAttributeValues:
            item["cleanupState"] = ExpressionAttributeValues[":cleanup_status"]
        if ":malware_status" in ExpressionAttributeValues:
            item["malwareScanStatus"] = ExpressionAttributeValues[":malware_status"]
        update_expression = _.get("UpdateExpression", "")
        if ":reconcile_pk" in ExpressionAttributeValues:
            item["GSI1PK"] = ExpressionAttributeValues[":reconcile_pk"]
            item["GSI1SK"] = ExpressionAttributeValues[":reconcile_sk"]
        remove_clause = update_expression.split("REMOVE", 1)[1] if "REMOVE" in update_expression else ""
        removed_attributes = {name.strip() for name in remove_clause.split(",")}
        if {"GSI1PK", "GSI1SK"}.issubset(removed_attributes):
            item.pop("GSI1PK", None)
            item.pop("GSI1SK", None)
        if "REMOVE expiresIn" in update_expression:
            item.pop("expiresIn", None)

    def scan(self, **kwargs):
        return {"Items": [copy.deepcopy(item) for item in self.items.values()]}

    def query(self, **kwargs):
        self.queries.append(dict(kwargs))
        return self.pages.pop(0) if self.pages else {"Items": []}


class FakeBody:
    def __init__(self, content):
        self.content = content
        self.closed = False

    def read(self, _size=-1):
        return self.content

    def close(self):
        self.closed = True


class FakeS3:
    def __init__(self):
        self.aborted, self.completed, self.deleted, self.errors, self.on_abort = [], [], [], {}, None
        self.created_uploads = []
        self.media_header = b"\x1a\x45\xdf\xa3" + b"\x00" * 60
        self.completed_parts = []
        self.parts = [{"PartNumber": 1, "ETag": '"0123456789abcdef0123456789abcdef"', "Size": 4096}]
        self.presigned = []
        self.object_exists = True
        self.malware_scan_status = "NO_THREATS_FOUND"
        self.tagging_calls = []

    def _maybe_fail(self, name):
        if name in self.errors:
            raise self.errors[name]

    def create_multipart_upload(self, **kwargs):
        self.created_uploads.append(copy.deepcopy(kwargs))
        return {"UploadId": f"upload-{len(self.created_uploads)}"}

    def abort_multipart_upload(self, **kwargs):
        if self.on_abort:
            hook, self.on_abort = self.on_abort, None
            hook()
        self._maybe_fail("abort")
        if self.aborted:
            raise ClientError("NoSuchUpload")
        self.aborted.append(kwargs["UploadId"])

    def list_parts(self, **kwargs):
        self._maybe_fail("list_parts")
        marker = int(kwargs.get("PartNumberMarker", 0))
        return {"Parts": [copy.deepcopy(p) for p in self.parts if p["PartNumber"] > marker],
                "IsTruncated": False}

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        self.presigned.append((operation, Params["PartNumber"], ExpiresIn))
        return f"https://s3.example.test/{Params['PartNumber']}?signed=1"

    def complete_multipart_upload(self, **kwargs):
        self._maybe_fail("complete")
        self.completed.append(kwargs["UploadId"])
        self.completed_parts.append(copy.deepcopy(kwargs["MultipartUpload"]["Parts"]))
        return {"VersionId": "version-1"}

    def list_object_versions(self, **kwargs):
        self._maybe_fail("list_versions")
        if not self.object_exists:
            return {"Versions": [], "DeleteMarkers": [], "IsTruncated": False}
        return {
            "Versions": [{
                "Key": kwargs["Prefix"], "VersionId": "version-1",
                "Size": 4096, "IsLatest": True,
            }],
            "DeleteMarkers": [], "IsTruncated": False,
        }

    def delete_object(self, **kwargs):
        self._maybe_fail("delete")
        self.deleted.append((kwargs["Key"], kwargs.get("VersionId")))
        if kwargs.get("VersionId") == "version-1":
            self.object_exists = False

    def delete_objects(self, **kwargs):
        self._maybe_fail("delete")
        objects = kwargs["Delete"]["Objects"]
        for item in objects:
            self.deleted.append((item["Key"], item.get("VersionId")))
            if item.get("VersionId") == "version-1":
                self.object_exists = False
        return {"Deleted": copy.deepcopy(objects)}

    def get_object_tagging(self, **kwargs):
        self._maybe_fail("tagging")
        self.tagging_calls.append((kwargs["Key"], kwargs.get("VersionId")))
        if self.malware_scan_status is None:
            return {"TagSet": []}
        return {"TagSet": [{
            "Key": "GuardDutyMalwareScanStatus",
            "Value": self.malware_scan_status,
        }]}

    def head_object(self, **_):
        self._maybe_fail("head")
        if not self.object_exists:
            raise ClientError("404")
        return {"ContentLength": 4096, "ContentType": "audio/webm",
                "Metadata": {"session-id": SESSION, "asset-id": ASSET}, "VersionId": "version-1"}

    def get_object(self, **kwargs):
        self._maybe_fail("get")
        self.last_get_range = kwargs.get("Range")
        self.last_get_version = kwargs.get("VersionId")
        return {"Body": FakeBody(self.media_header)}


def records(state="UPLOAD_PENDING", user="user-1"):
    pk = f"USER#{user}"
    return [{"pk": pk, "sk": f"SESSION#{SESSION}", "state": "CREATED", "consentId": CONSENT, "speakerType": "own_voice", "createdAt": "t0"},
            {"pk": pk, "sk": f"ASSET#{ASSET}", "entityType": "ASSET", "assetId": ASSET, "sessionId": SESSION, "state": state, "objectKey": f"raw/{user}/{SESSION}/{ASSET}", "uploadId": "up-1",
             "partCount": 1, "expectedSizeBytes": 4096, "contentType": "audio/webm"}]


def event(route, user="user-1", session=SESSION, asset=ASSET, body=None):
    return {"routeKey": route, "pathParameters": {"sessionId": session, "assetId": asset},
            "requestContext": {"http": {"method": route.split()[0]}, "authorizer": {"jwt": {"claims": {"sub": user}}}},
            "body": json.dumps(body) if body is not None else None}
