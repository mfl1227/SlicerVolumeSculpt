import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'VolumeSculpt'))

from VolumeSculptLib.geometry import build_closed_frustum, polydata_to_mask, simplify_polyline


def test_rectangular_frustum():
    near = [(10,10,0),(30,10,0),(30,30,0),(10,30,0)]
    far = [(10,10,20),(30,10,20),(30,30,20),(10,30,20)]
    poly = build_closed_frustum(near, far)
    mask = polydata_to_mask(poly, (0,39,0,39,0,29), (30,40,40))
    assert mask[10,20,20]
    assert not mask[10,5,5]
    assert mask.sum() > 8000


def test_simplify():
    pts = [(x, 10 + (x % 2) * 0.2) for x in range(100)]
    out = simplify_polyline(pts, max_points=32)
    assert 2 <= len(out) <= 32


if __name__ == '__main__':
    test_rectangular_frustum()
    test_simplify()
    print('VolumeSculpt geometry tests: PASS')
