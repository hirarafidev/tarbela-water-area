"""Checks for the small maths helpers. Run with: python -m unittest discover tests"""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import geo_common as gc  # noqa: E402


class GeoCommonTests(unittest.TestCase):
    def test_utm_zone(self):
        self.assertEqual(gc.utm_epsg(73.08, 31.42), 32643)  # Faisalabad
        self.assertEqual(gc.utm_epsg(67.01, 24.86), 32642)  # Karachi
        self.assertEqual(gc.utm_epsg(-70.0, -33.0), 32719)  # southern hemisphere

    def test_sentinel2_offset(self):
        self.assertEqual(gc.s2_offset_for("05.10"), -1000)
        self.assertEqual(gc.s2_offset_for("03.01"), 0)
        self.assertEqual(gc.s2_offset_for(None, datetime(2023, 3, 1, tzinfo=timezone.utc)), -1000)
        self.assertEqual(gc.s2_offset_for(None, datetime(2021, 3, 1)), 0)

    def test_normalized_difference(self):
        out = gc.normalized_difference(np.array([0.4, 0.0]), np.array([0.1, 0.0]))
        self.assertAlmostEqual(out[0], 0.6)
        self.assertTrue(np.isnan(out[1]))

    def test_scene_classification(self):
        scl = np.array([[4, 5, 6], [8, 9, 11], [0, 3, 2]])
        usable = gc.scl_usable(scl)
        self.assertEqual(usable.tolist(), [[True, True, True], [False, False, False], [False, False, True]])
        # snow (11) is not counted as a blocked view
        self.assertAlmostEqual(gc.blocked_share(scl), 100 * 4 / 9)

    def test_largest_component(self):
        mask = np.zeros((6, 6), dtype=bool)
        mask[0:3, 0:3] = True
        mask[5, 5] = True
        kept = gc.largest_component(mask)
        self.assertEqual(int(kept.sum()), 9)
        self.assertFalse(kept[5, 5])
        self.assertEqual(int(gc.largest_component(np.zeros((3, 3), bool)).sum()), 0)

    def test_bbox(self):
        self.assertEqual(gc.parse_bbox("67.4,26.3,68.1,27.3"), (67.4, 26.3, 68.1, 27.3))
        with self.assertRaises(ValueError):
            gc.parse_bbox("68,26,67,27")

    def test_names(self):
        self.assertEqual(gc.normalise_name("Dera Ghazi-Khan"), "deraghazikhan")


if __name__ == "__main__":
    unittest.main()
