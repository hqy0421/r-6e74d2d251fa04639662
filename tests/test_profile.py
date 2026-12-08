from pathlib import Path
import tempfile
import unittest

from leafprofile.catalog import Store
from leafprofile.desk import Desk, DeskError
from leafprofile.features import describe
from leafprofile.geometry import DrawingError, parse_sketch
from leafprofile.matcher import OfflineMatcher, Reference
from leafprofile.samples import references, trials


def drawing(key):
    return next(item["sketch"] for item in trials() if item["id"] == key)


class GeometryTests(unittest.TestCase):
    def test_rotated_translated_scaled_has_same_descriptors(self):
        sketch = drawing("frost")

        def transform(points):
            return [[381 - 2 * y, 115 + 2 * x] for x, y in points]

        moved = {**sketch, "outline": transform(sketch["outline"]),
                 "veins": [{**stroke, "points": transform(stroke["points"])} for stroke in sketch["veins"]]}
        a, b = (describe(parse_sketch(obj)) for obj in (sketch, moved))
        for channel in a.groups:
            for left, right in zip(a.groups[channel], b.groups[channel], strict=True):
                self.assertAlmostEqual(left, right, places=10)
        for left, right in zip(a.evidence["proportion"]["sections"], b.evidence["proportion"]["sections"]):
            for p, q in zip(transform(left), right, strict=True):
                for wanted, actual in zip(p, q, strict=True):
                    self.assertAlmostEqual(wanted, actual)

    def test_non_simple_outline_rejected(self):
        sketch = {"outline": [[0, 0], [2, 2], [0, 2], [2, 0], [3, 0], [3, -1], [2, -2], [0, -1]],
                  "base": 0, "tip": 4}
        with self.assertRaises(DrawingError):
            parse_sketch(sketch)

    def test_optional_veins_and_nonfinite_coordinates(self):
        raw = drawing("no-veins")
        self.assertIsNone(describe(parse_sketch(raw)).groups["veins"])
        raw["outline"][0][0] = float("inf")
        with self.assertRaises(DrawingError):
            parse_sketch(raw)


class MatcherTests(unittest.TestCase):
    def test_distinct_rejection_reasons(self):
        model = OfflineMatcher()
        refs = [Reference(**ref) for ref in references()]
        subject = describe(parse_sketch(drawing("needle")))
        hits = model.rank(subject, refs)
        self.assertEqual("suggested", hits["state"])
        self.assertEqual("reed", hits["suggested"])
        self.assertEqual("outside", model.rank(describe(parse_sketch(drawing("outside"))), refs)["state"])
        clone = Reference("clone", "fan", "对照试片", refs[0].sketch)
        candidates = model.rank(describe(parse_sketch(refs[0].sketch)), [refs[0], clone])
        self.assertEqual("ambiguous", candidates["state"])
        self.assertIsNone(candidates["suggested"])
        self.assertEqual(0, candidates["gap"])
        self.assertEqual("empty", model.rank(subject, [])["state"])

    def test_evidence_marks_only_shared_channels(self):
        query = describe(parse_sketch(drawing("no-veins")))
        result = OfflineMatcher().rank(query, [Reference(**ref) for ref in references()])
        for candidate in result["candidates"]:
            parts = candidate["parts"]
            self.assertFalse(parts["veins"]["used"])
            self.assertIsNone(parts["veins"]["distance"])
            self.assertTrue(parts["proportion"]["used"])
            self.assertEqual(7, len(parts["proportion"]["query"]["sections"]))
            self.assertEqual(2, len(parts["margin"]["reference"]["sections"]))
            expected = (parts["proportion"]["distance"] * .50 + parts["margin"]["distance"] * .25) / .75
            self.assertAlmostEqual(candidate["distance"], expected)


class DeskTests(unittest.TestCase):
    def test_enrollment_rerun_and_reopen_keep_initial_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.sqlite3"
            desk = Desk(Store(path))
            case = desk.submit(drawing("outside"), "巡展试片")
            case_id = case["id"]
            initial = case["verdicts"][0]
            added = desk.enroll(case_id, "fan", "馆员已确认")
            self.assertTrue(added["added"])
            self.assertFalse(desk.enroll(case_id, "fan", None)["added"])
            with self.assertRaises(DeskError) as conflict:
                desk.enroll(case_id, "heart", None)
            self.assertEqual(409, conflict.exception.status)
            reopened = Desk(Store(path)).rerun(case_id)
            current = next(row for row in reopened["verdicts"] if row["id"] == reopened["active_verdict"])
            self.assertEqual("fan", current["result"]["suggested"])
            self.assertEqual(0, current["result"]["candidates"][0]["distance"])
            self.assertIn(added["reference"]["id"], current["reference_ids"])
            self.assertNotIn(added["reference"]["id"], initial["reference_ids"])
            self.assertIn(initial, reopened["verdicts"])

    def test_replaceable_adapter_receives_extracted_profile_and_reference_snapshot(self):
        class TestAdapter:
            def rank(self, profile, refs):
                return {"area": profile.groups["proportion"][0], "ids": [r.id for r in refs]}

        with tempfile.TemporaryDirectory() as temp:
            desk = Desk(Store(Path(temp) / "test.sqlite3"), TestAdapter())
            result = desk.submit(drawing("needle"), None)["verdicts"][0]["result"]
            self.assertGreater(result["area"], 0)
            self.assertEqual(len(result["ids"]), 8)
