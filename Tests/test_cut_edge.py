"""Run with a Python interpreter providing NumPy and VTK."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "VolumeSculpt"))
from VolumeSculptLib.geometry import build_closed_frustum, polydata_to_mask, simplify_polyline


def raster(points):
    near, far = [[(x, y, z) for x, y in points] for z in (0, 5)]
    return polydata_to_mask(build_closed_frustum(near, far), (0, 25, 0, 25, 0, 5), (6, 26, 26))


def test_release_inside_sampling_distance():
    points = [(0, 0), (20, 0), (20, 20), (0, 20), (2, 19)]
    actual = simplify_polyline(points)
    assert actual[-1] == points[-1], actual
    np.testing.assert_array_equal(raster(actual), raster(points))


def test_release_nearly_collinear_with_closing_edge():
    points = [(0, 0), (20, 0), (20, 20), (0, 20), (1, 10)]
    assert simplify_polyline(points)[-1] == points[-1]


def test_budget_and_exact_closure():
    points = [(i * 4, (i % 2) * 8) for i in range(120)] + [(477, 7)]
    actual = simplify_polyline(points, max_points=16)
    assert len(actual) <= 16
    assert (actual[0], actual[-1]) == (points[0], points[-1])
    square = [(0, 0), (20, 0), (20, 20), (0, 20)]
    assert simplify_polyline(square + [square[0]]) == square
    assert simplify_polyline([(1, 2)] * 5) == [(1, 2)]


if __name__ == "__main__":
    test_release_inside_sampling_distance()
    test_release_nearly_collinear_with_closing_edge()
    test_budget_and_exact_closure()
    print("Lasso closing edge: PASS")
