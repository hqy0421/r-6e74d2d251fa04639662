from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from leafprofile.catalog import Store
from leafprofile.desk import Desk
from leafprofile.figures.export import sections_csv, worksheet_html
from leafprofile.geometry import DrawingError, Frame
from leafprofile.measure.envelope import describe_envelope
from leafprofile.measure.overlay import intervals_of, intersections
from leafprofile.measure.sections import area_between, profile_at, side_area
from leafprofile.measure.sources import MeasurementError, measure_pair
from leafprofile.measure.worksheet import Worksheets

BASE = {"kind": "trial", "key": "needle", "scale_mm": 125}
COMP = {"kind": "trial", "key": "frost", "scale_mm": 160}
POSITIONS = [10, 50, 90]


class MeasurementTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "leaf.sqlite"
        self.store = Store(self.path)

    def test_real_measurement_normalizes_original_points_and_converts_physical_units(self):
        data = measure_pair(self.store, {"first": BASE, "second": COMP, "stations": POSITIONS})
        leaf = data["first"]
        samples = leaf["sections"]
        self.assertEqual(data["stations"], POSITIONS)
        self.assertEqual(len(samples[1]["source"]), 1)
        self.assertAlmostEqual(samples[1]["width_ratio"] * BASE["scale_mm"], samples[1]["width_mm"])
        self.assertAlmostEqual(leaf["area_ratio"] * BASE["scale_mm"] ** 2, leaf["area_mm2"])
        self.assertAlmostEqual(leaf["positive"] + leaf["negative"], leaf["area_ratio"])
        self.assertTrue(data["delta"]["both_measured"])
        with self.assertRaises(DrawingError):
            measure_pair(self.store, {"first": BASE, "stations": [30, 30]})

    def test_disjoint_intervals_are_never_measured_as_leaf_mass(self):
        polygon = ((0, 0), (1, 0), (1, 1), (.2, 1), (.2, 2), (1, 2), (1, 3), (0, 3))
        frame = Frame((0, 0), (1, 0))
        middle = profile_at(polygon, frame, .6)
        self.assertEqual((middle.ratio, middle.empty_space), (2, 1))
        self.assertEqual(middle.source, (((.6, 0), (.6, 1)), ((.6, 2), (.6, 3))))
        self.assertAlmostEqual(area_between(polygon, .4, .5), .2)
        self.assertAlmostEqual(side_area(polygon, 1), 2.2)

    def test_reference_case_and_notes_are_independent(self):
        verdict = Desk(self.store).submit(
            measure_pair(self.store, {"first": BASE, "stations": POSITIONS})["first"]["sketch"], "真实观察稿")
        book = Worksheets(self.store)
        source = {"kind": "case", "key": verdict["id"], "scale_mm": 178}
        raw = book.create({"first": source, "title": "实尺 <原图>", "purpose": "点位复查"})
        newer = book.change(raw["id"], {"revision": 1, "operation": "note", "category": "说明", "text": "写对尺寸"})
        with self.assertRaisesRegex(MeasurementError, "更新"):
            book.change(raw["id"], {"revision": 1, "operation": "remove"})
        reread = Worksheets(Store(self.path)).read(newer["id"])
        self.assertEqual(reread["measures"], raw["measures"])
        self.assertEqual(reread["revision"], 2)
        self.assertIn("写对尺寸", worksheet_html(reread).decode())
        self.assertIn("实尺 &lt;原图&gt;", worksheet_html(reread).decode())
        self.assertIn("178", sections_csv(reread, "both").decode("utf-8-sig"))
        self.assertEqual(len(Desk(self.store).load(verdict["id"])["verdicts"]), 1)

    def test_sample_envelope_returns_actual_cuts_and_scaled_changes(self):
        source = measure_pair(self.store, {"first": BASE, "stations": POSITIONS})["first"]
        exact = describe_envelope(source["sketch"], 125, POSITIONS, 0)
        self.assertTrue(all(row["delta"] == 0 for row in exact["rows"]))
        bounds = describe_envelope(source["sketch"], 125, POSITIONS, 5)
        self.assertTrue(any(row["delta"] > 0 for row in bounds["rows"]))
        for row in bounds["rows"]:
            self.assertTrue(row["minimum"] <= row["current"] <= row["maximum"])
            self.assertAlmostEqual(row["delta"] * 125, row["delta_mm"])
            self.assertTrue(row["evidence"][0])

    def test_overlay_compares_real_regions_of_width_not_just_first_and_last_point(self):
        same = measure_pair(self.store, {"first": BASE, "second": BASE, "stations": POSITIONS})
        report = intervals_of(same["first"], same["second"], True)
        self.assertAlmostEqual(report["approximate"]["shared"], 1)
        self.assertEqual(report["unit"], "mm")
        self.assertEqual(report["stations"][1]["position"], 62.5)
        self.assertEqual(intersections(((0, 1), (2, 3)), ((.5, 2.5),)), [(.5, 1), (2, 2.5)])
        changed = measure_pair(self.store, {"first": BASE, "second": COMP, "stations": POSITIONS})
        self.assertLess(intervals_of(changed["first"], changed["second"], False)["approximate"]["shared"], 1)
        with self.assertRaises(MeasurementError):
            intervals_of(same["first"], dict(same["second"], scale_mm=None), True)

