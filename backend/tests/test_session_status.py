import json
import unittest
from unittest import mock

from fakes import ASSET, OTHER_SESSION, SESSION, FakeTable, event, records

import app

ROUTE = "GET /recording-sessions/{sessionId}"
SAFE_FIELDS = {"assetId", "segmentId", "state", "contentType", "expectedSizeBytes", "actualSizeBytes", "createdAt", "updatedAt"}


class SessionStatusTests(unittest.TestCase):
    def call(self, table, **kwargs):
        with mock.patch.object(app, "table", table):
            result = app.handler(event(ROUTE, **kwargs), None)
        return result["statusCode"], json.loads(result["body"])

    def test_follows_every_page_and_sorts_assets(self):
        table = FakeTable(*records())
        table.pages = [{"Items": [{"assetId": "b", "createdAt": "t2"}], "LastEvaluatedKey": {"sk": "ASSET#b"}},
                       {"Items": [], "LastEvaluatedKey": {"sk": "ASSET#c"}},
                       {"Items": [{"assetId": "a", "createdAt": "t1"}]}]
        status, body = self.call(table)
        self.assertEqual(status, 200)
        self.assertEqual([a["assetId"] for a in body["assets"]], ["a", "b"])
        self.assertEqual([q.get("ExclusiveStartKey") for q in table.queries], [None, {"sk": "ASSET#b"}, {"sk": "ASSET#c"}])

    def test_empty_session_returns_empty_list(self):
        status, body = self.call(FakeTable(*records()))
        self.assertEqual((status, body["assets"]), (200, []))

    def test_other_users_session_is_not_found_and_not_queried(self):
        table = FakeTable(*records(user="user-1"))
        status, _ = self.call(table, user="user-2")
        self.assertEqual((status, table.queries), (404, []))

    def test_query_is_limited_to_caller_partition_and_session(self):
        table = FakeTable(*records())
        self.call(table)
        expression = table.queries[0]["FilterExpression"].get_expression()
        self.assertEqual(expression["values"][1], SESSION)
        self.assertNotEqual(expression["values"][1], OTHER_SESSION)

    def test_response_allowlists_asset_fields(self):
        table = FakeTable(*records())
        table.pages = [{"Items": [{"assetId": ASSET, "objectKey": "raw/secret", "uploadId": "u", "pk": "USER#user-1", "consentId": "c"}]}]
        status, body = self.call(table)
        self.assertEqual(status, 200)
        self.assertEqual(set(body["assets"][0]), SAFE_FIELDS)
        self.assertNotIn("consentId", body)


if __name__ == "__main__":
    unittest.main()
