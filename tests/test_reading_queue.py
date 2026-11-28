import contextlib
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from src import reading_queue as queue


def record(doi, title):
    return {"DOI": doi, "title": [title], "type": "journal-article",
            "issued": {"date-parts": [[2020]]}}


def payload(*items):
    return json.dumps({"message": {"items": items}}).encode()


class ReadingQueueTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        self.request = self.root / "test.json"
        self.request.write_text(json.dumps({
            "topic": "reproducible science", "since": "2013-01-01", "take": 2,
        }))
        self.source = self.root / "metadata.json"
        self.source.write_bytes(payload(record("10.55555/test.example", "Benchmark for reproducible science")))
        self.desk = self.root / "desk"

    def run_cli(self, sample=True):
        with contextlib.redirect_stdout(StringIO()) as captured:
            queue.run(self.request, self.desk, self.source if sample else None)
        return [json.loads(line) for line in captured.getvalue().splitlines()]

    def test_once_writes_a_real_reading_brief_with_source(self):
        trace = self.run_cli()
        self.assertEqual([event["event"] for event in trace],
                         ["request_read", "source_read", "queue_selected", "report_written"])
        report = (self.desk / trace[-1]["report"]).read_text()
        self.assertIn("https://doi.org/10.55555/test.example", report)
        self.assertIn("Matched terms: reproducible, science", report)

    def test_replay_restores_the_same_brief_without_reselecting(self):
        trace = self.run_cli()
        report = self.desk / trace[-1]["report"]
        before = report.read_bytes()
        report.unlink()
        trace = self.run_cli()
        self.assertEqual(trace[-1]["event"], "replayed_existing")
        self.assertEqual(report.read_bytes(), before)

    def test_case_normalisation_and_missing_or_hostile_doi(self):
        good = record("10.55555/R1", "Reproducible science methods")
        duplicate = record("10.55555/r1", "A different title")
        unsafe = record("https://example.net/?token=not-a-doi", "Incorrect DOI")
        papers, bad, dup = queue.parse_response(payload(good, duplicate, unsafe, {}))
        self.assertEqual([p.doi for p in papers], ["10.55555/r1"])
        self.assertEqual((bad, dup), (2, 1))

    def test_untrusted_source_text_is_displayed_as_data(self):
        untrusted = "&lt;tag&gt; Reproducible science ![image](https://example.org/a)"
        self.source.write_bytes(payload(record("10.55555/r2", untrusted)))
        trace = self.run_cli()
        report = (self.desk / trace[-1]["report"]).read_text()
        self.assertNotIn("<tag>", report)
        self.assertNotIn("![image]", report)
        self.assertIn("&lt;tag&gt;", report)

    def test_new_job_does_not_add_previous_doi_again(self):
        self.run_cli()
        other = self.root / "second.json"
        self.request.rename(other)
        self.request = other
        trace = self.run_cli()
        self.assertEqual(trace[-2]["dois"], [])
        with sqlite3.connect(self.desk / "sample.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM papers").fetchone(), (1,))

    def test_model_ranks_method_guide_above_editorial(self):
        self.assertGreater(queue.method_score("Benchmark comparing estimators and reproducible code"),
                           queue.method_score("Editorial introduction to a special issue"))

    def test_source_retry_is_bounded_and_contributes_once(self):
        failure = HTTPError(queue.CROSSREF, 503, "Unavailable", {"Retry-After": "0"}, None)
        with patch.object(queue, "fetch", side_effect=[failure, self.source.read_bytes()]) as mocked:
            trace = self.run_cli(sample=False)
        self.assertEqual(mocked.call_count, 2)
        self.assertIn("retry_read", [e["event"] for e in trace])
        self.assertTrue((self.desk / "live.sqlite3").exists())

    def test_failed_read_does_not_consume_a_paper(self):
        self.source.write_bytes(b"invalid json")
        with self.assertRaises(ValueError):
            self.run_cli()
        self.assertFalse((self.desk / "reports").exists())
        with sqlite3.connect(self.desk / "sample.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM papers").fetchone(), (0,))

    def test_unknown_request_action_is_rejected_before_creating_desk(self):
        self.request.write_text('{"topic":"reproducible","since":"2013-01-01","take":1,"action":"send"}')
        with self.assertRaises(ValueError):
            self.run_cli()
        self.assertFalse(self.desk.exists())


if __name__ == "__main__":
    unittest.main()
