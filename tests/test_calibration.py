"""Tests for series-separated rejection calibration and threshold versioning."""

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
import unittest
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from leafprofile.calibration import (
    CalibrationError,
    SERIES_SPECS,
    build_report,
    validate_thresholds,
)
from leafprofile.catalog import Store
from leafprofile.desk import Desk
from leafprofile.features import describe
from leafprofile.geometry import parse_sketch
from leafprofile.matcher import OfflineMatcher, Reference
from leafprofile.samples import references, trials
from leafprofile.web import handler_for


def drawing(key):
    return next(item["sketch"] for item in trials() if item["id"] == key)


def fresh_desk(temp):
    return Desk(Store(Path(temp) / "calibration.sqlite3"))


class CalibrationReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.desk = fresh_desk(self.temp.name)
        self.report = self.desk.calibration_report()

    def tearDown(self):
        self.temp.cleanup()

    def test_panel_covers_five_trials_and_eight_reference_tracings(self):
        report = self.report
        self.assertEqual("leafprofile-calibration/1", report["schema"])
        self.assertEqual(13, len(report["items"]))
        keys = {item["key"] for item in report["items"]}
        self.assertEqual(
            {f"trial:{tid['id']}" for tid in trials()} |
            {f"reference:{ref['id']}" for ref in references()},
            keys,
        )
        # Six declared series: four board series plus outside and boundary.
        self.assertEqual(6, len(SERIES_SPECS))
        self.assertEqual(6, len(report["series"]))

    def test_every_row_excludes_all_same_series_references(self):
        for row in self.report["items"]:
            excluded = set(row["excluded_reference_ids"])
            # The ranked pool never contains an excluded series reference.
            for candidate in row["grouped"]["candidates"]:
                self.assertNotIn(candidate["reference_id"], excluded)
            # The excluded set is exactly the live members of the series.
            spec = next(spec for spec in SERIES_SPECS if spec.id == row["series_id"])
            self.assertTrue(excluded.issuperset(spec.ref_ids))

    def test_drained_classes_are_counted_as_out_of_library(self):
        stats = self.report["statistics"]
        self.assertEqual({"drained": 11, "outside": 1, "boundary": 1}, stats["buckets"])
        self.assertEqual(11, stats["drained_count"])
        self.assertEqual(1, stats["outside_count"])
        # The mandated aggregation: emptied-own-class rows plus the explicit
        # out-of-library trial are tallied together as library-external.
        self.assertEqual(12, stats["out_of_library_count"])
        drained = [row for row in self.report["items"] if row["bucket"] == "drained"]
        self.assertEqual(11, len(drained))
        self.assertTrue(all(not row["own_class_remaining"] for row in drained))
        self.assertTrue(all(row["taxon"] for row in drained))

    def test_raw_distances_ties_and_rule_outcomes_are_visible(self):
        by_key = {row["key"]: row for row in self.report["items"]}

        between = by_key["trial:between"]
        self.assertEqual("boundary", between["bucket"])
        self.assertEqual("reed", between["grouped"]["nearest_taxon"])
        self.assertAlmostEqual(0.2054, between["grouped"]["nearest_distance"], places=3)
        self.assertAlmostEqual(0.0021, between["grouped"]["gap"], places=3)
        self.assertTrue(between["grouped"]["tie"])
        self.assertEqual(["澄针叶", "圆幕叶"], between["grouped"]["tie_pair"])
        # Factory rule lets the distance pass and rejects on the tiny gap.
        self.assertEqual("ambiguous", between["grouped"]["current_outcome"]["state"])
        # The suggested envelope distance rejects it on the distance gate.
        self.assertEqual("outside", between["grouped"]["suggested_outcome"]["state"])

        outside = by_key["trial:outside"]
        self.assertEqual("outside", outside["bucket"])
        self.assertAlmostEqual(0.8241, outside["grouped"]["nearest_distance"], places=3)
        self.assertEqual("outside", outside["grouped"]["current_outcome"]["state"])

        fan_two = by_key["reference:fan-2"]
        self.assertTrue(fan_two["grouped"]["tie"])
        self.assertAlmostEqual(0.0203, fan_two["grouped"]["gap"], places=3)
        # Distance gate is evaluated before the gap gate.
        self.assertEqual("outside", fan_two["grouped"]["current_outcome"]["state"])

        tie_keys = {tie["key"] for tie in self.report["ties"]}
        self.assertEqual({"trial:between", "trial:outside", "reference:fan-2"}, tie_keys)
        self.assertEqual(3, self.report["statistics"]["tie_count"])

    def test_naive_contrast_shows_the_leakage_inflation(self):
        by_key = {row["key"]: row for row in self.report["items"]}
        reed_one = by_key["reference:reed-1"]
        # Self row removed; the sibling tracing of the same board remains and
        # gives a tiny distance — the optimistic "one tracing tests another".
        self.assertEqual("reed-2", reed_one["naive"]["candidates"][0]["reference_id"])
        self.assertAlmostEqual(0.0240, reed_one["naive"]["nearest_distance"], places=3)
        self.assertAlmostEqual(0.0240, reed_one["same_series_best_distance"], places=3)
        self.assertLess(reed_one["naive"]["nearest_distance"],
                        reed_one["grouped"]["nearest_distance"] / 10)
        stats = self.report["statistics"]
        self.assertEqual(11, stats["naive_suggested_correct"])
        self.assertAlmostEqual(0.0349, stats["match_envelope"]["same_series_max"], places=3)
        self.assertAlmostEqual(0.2621, stats["external_envelope"]["grouped_external_min"], places=3)

    def test_suggestion_is_deterministic_and_brackets_the_envelopes(self):
        suggestion = self.report["suggestion"]
        self.assertEqual("series-envelope-v1", suggestion["rule"])
        self.assertEqual(0.148, suggestion["distance"])
        self.assertEqual(0.036, suggestion["gap"])
        self.assertGreater(suggestion["distance"],
                           self.report["statistics"]["match_envelope"]["same_series_max"])
        self.assertLess(suggestion["distance"],
                         self.report["statistics"]["external_envelope"]["grouped_external_min"])
        self.assertIn("距离上限建议", suggestion["rationale"])
        # The core report is a pure function of the snapshot and rule.
        refs = self.desk.store.snapshot()
        rule = self.desk.active_rule()
        first = build_report(refs, rule)
        again = build_report(refs, rule)
        self.assertEqual(json.dumps(first, sort_keys=True, ensure_ascii=False),
                         json.dumps(again, sort_keys=True, ensure_ascii=False))
        # The desk facade adds the archived policy history.
        self.assertEqual([], self.report["policies"])

    def test_both_rules_reject_every_protocol_rejection_row(self):
        self.assertEqual(13, self.report["statistics"]["current_rule_eval"]["correct"])
        self.assertEqual(13, self.report["statistics"]["suggested_rule_eval"]["correct"])
        self.assertEqual({"outside": 12, "ambiguous": 1},
                         self.report["statistics"]["current_rule_eval"]["states"])
        self.assertEqual({"outside": 13},
                         self.report["statistics"]["suggested_rule_eval"]["states"])

    def test_validate_thresholds(self):
        self.assertEqual((0.2, 0.036), validate_thresholds(0.2, 0.036))
        for bad in ((0, 0.1), (1.5, 0.1), (-0.1, 0.1), ("0.2", 0.1), (True, 0.1)):
            with self.assertRaises(CalibrationError):
                validate_thresholds(*bad)
        for bad_gap in (-0.01, 1.1, "x", False):
            with self.assertRaises(CalibrationError):
                validate_thresholds(0.2, bad_gap)


class ThresholdVersioningTests(unittest.TestCase):
    def test_adopt_versions_rules_and_archived_verdicts_keep_theirs(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "v.sqlite3")
            desk = Desk(store)
            report = desk.calibration_report()

            case = desk.submit(drawing("needle"), "校准前的细长试片")
            case_id = case["id"]
            first_id = case["active_verdict"]
            first = next(v for v in case["verdicts"] if v["id"] == first_id)
            self.assertEqual(0, first["result"]["rule"]["version"])
            self.assertIsNone(first["result"]["rule"]["id"])
            self.assertEqual(0.21, first["result"]["thresholds"]["distance"])
            self.assertEqual(0.036, first["result"]["thresholds"]["gap"])
            self.assertEqual("suggested", first["result"]["state"])

            adopted = desk.adopt_thresholds({
                "distance": report["suggestion"]["distance"],
                "gap": report["suggestion"]["gap"],
                "source": "suggested",
            })
            self.assertEqual(1, adopted["policy"]["version"])
            self.assertEqual("suggested", adopted["policy"]["source"])
            self.assertAlmostEqual(0.148, adopted["policy"]["distance"], places=3)
            self.assertEqual(1, adopted["report"]["current_rule"]["version"])
            self.assertEqual(1, len(store.policies()))

            # A new judgement uses the enabled version.
            rerun = desk.rerun(case_id)
            second = next(v for v in rerun["verdicts"] if v["id"] == rerun["active_verdict"])
            self.assertEqual(1, second["result"]["rule"]["version"])
            self.assertEqual(adopted["policy"]["id"], second["result"]["rule"]["id"])
            self.assertAlmostEqual(0.148, second["result"]["thresholds"]["distance"], places=3)

            # The archived first verdict still displays the factory rule.
            archived_first = next(v for v in rerun["verdicts"] if v["id"] == first_id)
            self.assertEqual(0, archived_first["result"]["rule"]["version"])
            self.assertEqual(0.21, archived_first["result"]["thresholds"]["distance"])
            self.assertEqual(0.036, archived_first["result"]["thresholds"]["gap"])
            self.assertEqual("suggested", archived_first["result"]["state"])

            # The policy survives reopening the database.
            reopened_desk = Desk(Store(Path(temp) / "v.sqlite3"))
            self.assertEqual(1, reopened_desk.active_rule()["version"])
            self.assertAlmostEqual(0.148, reopened_desk.active_rule()["distance"], places=3)

            # A custom tight threshold actually changes later decisions.
            custom = reopened_desk.adopt_thresholds(
                {"distance": 0.005, "gap": 0.036, "source": "custom"})
            self.assertEqual(2, custom["policy"]["version"])
            self.assertEqual("custom", custom["policy"]["source"])
            third_run = reopened_desk.rerun(case_id)
            third = next(v for v in third_run["verdicts"] if v["id"] == third_run["active_verdict"])
            self.assertEqual("outside", third["result"]["state"])
            self.assertEqual(2, third["result"]["rule"]["version"])
            self.assertEqual(0.005, third["result"]["thresholds"]["distance"])

            # Every earlier verdict remains on its own archived rule.
            for verdict_id, version, distance in (
                (first_id, 0, 0.21),
                (second["id"], 1, 0.148),
                (third["id"], 2, 0.005),
            ):
                verdict = next(v for v in third_run["verdicts"] if v["id"] == verdict_id)
                self.assertEqual(version, verdict["result"]["rule"]["version"])
                self.assertAlmostEqual(distance, verdict["result"]["thresholds"]["distance"], places=3)

    def test_adopt_rejects_bad_values_without_creating_version(self):
        with tempfile.TemporaryDirectory() as temp:
            desk = fresh_desk(temp)
            with self.assertRaises(CalibrationError):
                desk.adopt_thresholds({"distance": 5, "gap": 0.036, "source": "custom"})
            with self.assertRaises(CalibrationError):
                desk.adopt_thresholds({"distance": 0.2, "gap": 2, "source": "custom"})
            self.assertEqual([], desk.store.policies())
            self.assertEqual(0, desk.active_rule()["version"])

    def test_suggested_source_requires_the_recommended_pair(self):
        with tempfile.TemporaryDirectory() as temp:
            desk = fresh_desk(temp)
            out = desk.adopt_thresholds({"distance": 0.2, "gap": 0.036, "source": "suggested"})
            self.assertEqual("custom", out["policy"]["source"])


class MatcherThresholdTests(unittest.TestCase):
    def test_injected_thresholds_drive_state_and_are_echoed(self):
        refs = [Reference(**ref) for ref in references()]
        query = describe(parse_sketch(drawing("needle")))
        factory = OfflineMatcher().rank(query, refs)
        self.assertEqual("suggested", factory["state"])
        self.assertEqual(0.21, factory["thresholds"]["distance"])

        rule = {"id": "abc", "version": 7, "source": "custom", "model": "profile-v1",
                "distance": 0.005, "gap": 0.036}
        tight = OfflineMatcher(0.005, 0.036, rule=rule).rank(query, refs)
        self.assertEqual("outside", tight["state"])
        self.assertEqual(0.005, tight["thresholds"]["distance"])
        self.assertEqual(7, tight["rule"]["version"])


class CalibrationHTTPTests(unittest.TestCase):
    def test_report_adopt_and_static_calibration_page(self):
        with tempfile.TemporaryDirectory() as temp:
            desk = fresh_desk(temp)
            with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(desk)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    with urlopen(origin + "/api/calibration", timeout=5) as response:
                        report = json.load(response)
                    self.assertEqual(13, len(report["items"]))

                    for path, marker in (
                        ("/calibration.html", "拒识校准"),
                        ("/calibration.js", "adopt-suggested"),
                        ("/calibration.css", "rank-grid"),
                        ("/", "/calibration.html"),
                        ("/", "rule-line"),
                    ):
                        with urlopen(origin + path, timeout=5) as response:
                            body = response.read().decode("utf-8")
                        self.assertIn(marker, body, path)

                    payload = json.dumps({
                        "distance": report["suggestion"]["distance"],
                        "gap": report["suggestion"]["gap"],
                        "source": "suggested",
                    }).encode()
                    request = Request(origin + "/api/calibration/adopt", data=payload,
                                      headers={"Content-Type": "application/json"}, method="POST")
                    with urlopen(request, timeout=5) as response:
                        adopted = json.load(response)
                    self.assertEqual(1, adopted["policy"]["version"])
                    self.assertEqual(13, len(adopted["report"]["items"]))

                    bad = Request(origin + "/api/calibration/adopt",
                                  data=json.dumps({"distance": 9, "gap": 0.1}).encode(),
                                  headers={"Content-Type": "application/json"}, method="POST")
                    with self.assertRaises(HTTPError) as raised:
                        urlopen(bad, timeout=5)
                    self.assertEqual(400, raised.exception.code)
                    error = json.loads(raised.exception.read())
                    self.assertIn("距离上限", error["error"])
                finally:
                    server.shutdown()
                    thread.join()


if __name__ == "__main__":
    unittest.main()
