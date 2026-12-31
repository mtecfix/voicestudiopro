import json
import unittest
from unittest import mock

from fakes import ASSET, OTHER_SESSION, SESSION, FakeS3, FakeTable, event, records

import app

QA = "GET /recording-sessions/{sessionId}/qa"
KEY = ("USER#user-1", f"ASSET#{ASSET}")


class SessionQaTests(unittest.TestCase):
    def setUp(self):
        self.table = FakeTable(*records())
        self.s3 = FakeS3()
        self.table.items[KEY]["segmentId"] = "segment-01"
        for name, fake in (("table", self.table), ("s3", self.s3)):
            patcher = mock.patch.object(app, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, session=SESSION):
        result = app.handler(event(QA, session=session), None)
        return result["statusCode"], json.loads(result["body"])

    def set_assets(self, items):
        self.table.pages = [{"Items": items}]

    # A segment is complete only after the asynchronous media QA worker passes it.
    # UPLOADED remains a pending state and is covered explicitly below.
    def asset(self, number, state="MEDIA_QA_PASSED", created="t1"):
        return {
            "pk": "USER#user-1",
            "sk": f"ASSET#asset-{number}",
            "assetId": f"asset-{number}",
            "sessionId": SESSION,
            "segmentId": f"segment-{number:02d}",
            "state": state,
            "createdAt": created,
        }

    def test_empty_session_reports_all_required_segments_missing(self):
        self.set_assets([])
        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["coveragePercent"], 0)
        self.assertEqual(report["missingSegmentIds"], [
            "segment-01", "segment-02", "segment-03", "segment-04"
        ])
        self.assertEqual(report["scope"], "SEGMENT_COMPLETENESS_ONLY")

    def test_all_required_segments_passing_media_qa_are_ready_for_deeper_audio_qa(self):
        self.set_assets([self.asset(number) for number in range(1, 5)])
        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["status"], "READY_FOR_AUDIO_QA")
        self.assertEqual(report["coveragePercent"], 100)
        self.assertEqual(report["completedSegmentCount"], 4)
        self.assertEqual(report["notEvaluated"], [
            "duration", "codec", "sample_rate", "channels", "clipping",
            "silence", "speech_presence", "noise_floor"
        ])

    def test_uploaded_segments_remain_pending_until_media_qa_passes(self):
        self.set_assets([
            self.asset(1, "UPLOADED"),
            self.asset(2, "MEDIA_QA_PASSED"),
        ])
        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["completedSegmentCount"], 1)
        self.assertEqual(report["coveragePercent"], 25)
        self.assertEqual(report["pendingSegmentIds"], ["segment-01"])
        self.assertEqual(report["segments"][0]["state"], "PENDING")

    def test_newer_pending_retake_supersedes_older_passed_segment(self):
        self.set_assets([
            self.asset(1, "MEDIA_QA_PASSED", created="t1"),
            {**self.asset(1, "UPLOADED", created="t2"), "assetId": "asset-1-retake", "sk": "ASSET#asset-1-retake"},
        ])

        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["completedSegmentCount"], 0)
        self.assertEqual(report["coveragePercent"], 0)
        self.assertEqual(report["pendingSegmentIds"], ["segment-01"])
        chosen = report["segments"][0]
        self.assertEqual(chosen["state"], "PENDING")
        self.assertEqual(chosen["assetId"], "asset-1-retake")

    def test_newer_failed_retake_supersedes_older_passed_segment(self):
        self.set_assets([
            self.asset(1, "MEDIA_QA_PASSED", created="t1"),
            {**self.asset(1, "MEDIA_QA_FAILED", created="t2"), "assetId": "asset-1-failed", "sk": "ASSET#asset-1-failed"},
        ])

        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["completedSegmentCount"], 0)
        self.assertEqual(report["coveragePercent"], 0)
        self.assertEqual(report["retakeSegmentIds"], ["segment-01"])
        chosen = report["segments"][0]
        self.assertEqual(chosen["state"], "RETAKE_REQUIRED")
        self.assertEqual(chosen["assetId"], "asset-1-failed")

    def test_newer_passed_retake_supersedes_older_failed_attempt(self):
        self.set_assets([
            self.asset(1, "MEDIA_QA_FAILED", created="t1"),
            {**self.asset(1, "MEDIA_QA_PASSED", created="t2"), "assetId": "asset-1-passed", "sk": "ASSET#asset-1-passed"},
        ])

        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["completedSegmentCount"], 1)
        self.assertEqual(report["coveragePercent"], 25)
        self.assertEqual(report["retakeSegmentIds"], [])
        chosen = report["segments"][0]
        self.assertEqual(chosen["state"], "UPLOADED")
        self.assertEqual(chosen["assetId"], "asset-1-passed")

    def test_pending_and_rejected_segments_are_reported_separately(self):
        self.set_assets([
            self.asset(1, "UPLOAD_PENDING"),
            self.asset(2, "REJECTED_FORMAT"),
        ])
        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["status"], "RETAKE_REQUIRED")
        self.assertEqual(report["pendingSegmentIds"], ["segment-01"])
        self.assertEqual(report["retakeSegmentIds"], ["segment-02"])
        self.assertEqual(report["missingSegmentIds"], ["segment-03", "segment-04"])

    def test_duplicate_media_qa_passed_segments_are_flagged_without_losing_coverage(self):
        self.set_assets([
            self.asset(1, created="t1"),
            {**self.asset(1, created="t2"), "assetId": "asset-1-new", "sk": "ASSET#asset-1-new"},
            self.asset(2), self.asset(3), self.asset(4),
        ])
        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["coveragePercent"], 100)
        self.assertEqual(report["duplicateSegmentIds"], ["segment-01"])
        chosen = next(item for item in report["segments"] if item["segmentId"] == "segment-01")
        self.assertEqual(chosen["assetId"], "asset-1-new")

    def test_report_follows_dynamodb_pagination(self):
        self.table.pages = [
            {"Items": [self.asset(1), self.asset(2)], "LastEvaluatedKey": {"pk": "USER#user-1", "sk": "ASSET#asset-2"}},
            {"Items": [self.asset(3), self.asset(4)]},
        ]

        status, report = self.call()

        self.assertEqual(status, 200)
        self.assertEqual(report["coveragePercent"], 100)
        self.assertEqual(len(self.table.queries), 2)
        self.assertIn("ExclusiveStartKey", self.table.queries[1])

    def test_non_owned_session_is_not_disclosed(self):
        status, report = self.call(session=OTHER_SESSION)
        self.assertEqual(status, 404)
        self.assertEqual(report["error"]["code"], "SESSION_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
