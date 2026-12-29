import json
import unittest
from unittest import mock

from fakes import ASSET, OTHER_SESSION, ClientError, FakeS3, FakeTable, event, records

import app

CANCEL = "POST /recording-sessions/{sessionId}/assets/{assetId}/cancel"
COMPLETE = "POST /recording-sessions/{sessionId}/assets/{assetId}/complete"
PARTS = {"parts": [{"partNumber": 1, "etag": '"0123456789abcdef0123456789abcdef"'}]}
KEY = ("USER#user-1", f"ASSET#{ASSET}")


class UploadLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.table, self.s3 = FakeTable(*records()), FakeS3()
        for name, fake in (("table", self.table), ("s3", self.s3)):
            patcher = mock.patch.object(app, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, route, **kwargs):
        if route == COMPLETE:
            kwargs.setdefault("body", PARTS)
        result = app.handler(event(route, **kwargs), None)
        return result["statusCode"], json.loads(result["body"])

    def state(self):
        return self.table.items[KEY]["state"]

    def test_concurrent_cancellations_both_succeed(self):
        inner = []
        self.s3.on_abort = lambda: inner.append(self.call(CANCEL))  # second request runs while the first is aborting
        outer = self.call(CANCEL)
        self.assertEqual((inner[0][0], outer[0], self.state()), (200, 200, "CANCELED"))

    def test_cancel_wins_race_then_completion_is_rejected(self):
        self.assertEqual(self.call(CANCEL)[0], 200)
        self.assertEqual(self.call(COMPLETE)[0], 409)
        self.assertEqual(self.s3.completed, [])

    def test_completion_wins_race_then_cancel_is_rejected(self):
        self.table.items[KEY]["state"] = "COMPLETING"
        self.assertEqual(self.call(CANCEL)[0], 409)
        self.assertEqual(self.s3.aborted, [])

    def test_retry_after_s3_abort_but_failed_database_write(self):
        self.table.fail_updates = [None, ClientError("ProvisionedThroughputExceededException")]
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual(self.state(), "CANCELING")
        self.assertEqual(self.call(CANCEL)[0], 200)
        self.assertEqual(self.state(), "CANCELED")

    def test_database_failure_before_abort_touches_nothing(self):
        self.table.fail_updates = [ClientError("InternalServerError")]
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual((self.state(), self.s3.aborted), ("UPLOAD_PENDING", []))

    def test_s3_abort_error_keeps_upload_retryable(self):
        self.s3.errors["abort"] = ClientError("InternalError")
        self.assertEqual(self.call(CANCEL)[0], 500)
        self.assertEqual(self.state(), "CANCELING")
        del self.s3.errors["abort"]
        self.assertEqual(self.call(CANCEL)[0], 200)

    def test_wrong_session_is_rejected_for_cancel_and_complete(self):
        self.assertEqual(self.call(CANCEL, session=OTHER_SESSION)[0], 404)
        self.assertEqual(self.call(COMPLETE, session=OTHER_SESSION)[0], 404)
        self.assertEqual(self.state(), "UPLOAD_PENDING")

    def test_known_gap_failed_completion_stays_completing(self):
        """Documents current behaviour: there is no recovery yet. Reconciliation (handoff task 5) must change this."""
        self.s3.errors["complete"] = ClientError("InternalError")
        self.assertEqual(self.call(COMPLETE)[0], 500)
        self.assertEqual(self.state(), "COMPLETING")
        self.assertEqual(self.call(COMPLETE)[0], 409)
        self.assertEqual(self.call(CANCEL)[0], 409)


if __name__ == "__main__":
    unittest.main()
