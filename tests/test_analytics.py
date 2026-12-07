import unittest, os
from unittest.mock import MagicMock, patch
from portal_lab import analytics


class AnalyticsTests(unittest.TestCase):
    def test_internal_marker_and_anonymous_counter(self):
        db = MagicMock()
        with patch.object(analytics, "_db", db), patch.dict(
            os.environ, {"ANALYTICS_TABLE": "test"}
        ):
            analytics.record(
                "browser", "page_views", {"headers": {"X-Portal-Test": "1"}}
            )
        t = db.Table.return_value
        self.assertEqual(t.put_item.call_args.kwargs["Item"]["pk"], "exclude#browser")
        self.assertEqual(
            t.update_item.call_args.kwargs["ExpressionAttributeNames"]["#metric"],
            "page_views",
        )
        self.assertNotIn("headers", str(t.update_item.call_args))

    def test_bots_and_unknown_metrics_not_counted(self):
        db = MagicMock()
        with patch.object(analytics, "_db", db), patch.dict(
            os.environ, {"ANALYTICS_TABLE": "test"}
        ):
            analytics.record(
                "browser", "page_views", {"headers": {"user-agent": "Googlebot"}}
            )
            analytics.record("browser", "arbitrary", {})
        db.Table.return_value.update_item.assert_not_called()

    def test_analytics_failure_does_not_break_request(self):
        db = MagicMock()
        db.Table.side_effect = RuntimeError("offline")
        with patch.object(analytics, "_db", db), patch.dict(
            os.environ, {"ANALYTICS_TABLE": "test"}
        ):
            analytics.record("browser", "page_views", {})

    def test_report_excludes_all_prior_activity_for_test_browser(self):
        import importlib.util, sys
        from pathlib import Path

        common = MagicMock()
        spec = importlib.util.spec_from_file_location(
            "usage_report", Path(__file__).resolve().parents[1] / "ops/usage.py"
        )
        report = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"ops.common": common}):
            spec.loader.exec_module(report)
        rows = [
            {
                "pk": "2026-12-06#a",
                "day": "2026-12-06",
                "actor": "a",
                "page_views": 2,
                "analyst_requests": 1,
                "analyst_answers": 1,
            },
            {"pk": "2026-12-05#a", "day": "2026-12-05", "actor": "a", "page_views": 1},
            {
                "pk": "2026-12-06#b",
                "day": "2026-12-06",
                "actor": "b",
                "page_views": 1,
                "analyst_requests": 1,
                "analyst_failures": 1,
            },
            {"pk": "exclude#b"},
        ]
        r = report.summarize(rows, "2026-12-05")
        self.assertEqual(r["public"]["visitors"], 1)
        self.assertEqual(r["public"]["page_views"], 3)
        self.assertEqual(r["public"]["analyst_answers"], 1)
        self.assertEqual(r["public"]["analyst_failures"], 0)
        self.assertEqual(r["excluded_testing"]["analyst_failures"], 1)
