import numpy as np
import vtk

# Regression test for the V1.0.9 hard density-range opacity function.
data_min = -1024.0
data_max = 3071.0
low = 180.0
high = 800.0
edge = 0.5
opacity_level = 1.0

f = vtk.vtkPiecewiseFunction()
points = []
if low > data_min:
    points.append((data_min, 0.0))
    points.append((max(data_min, low - edge), 0.0))
points.append((low, opacity_level))
if high > low:
    points.append((high, opacity_level))
if high < data_max:
    points.append((min(data_max, high + edge), 0.0))
    points.append((data_max, 0.0))

collapsed = {}
for x, y in points:
    collapsed[float(x)] = max(collapsed.get(float(x), 0.0), float(y))
for x in sorted(collapsed):
    f.AddPoint(x, collapsed[x])

assert f.GetValue(179.0) == 0.0
assert f.GetValue(180.0) > 0.99
assert f.GetValue(500.0) > 0.99
assert f.GetValue(800.0) > 0.99
assert f.GetValue(801.0) == 0.0

# Export path is deliberately exact numeric thresholding, not opacity sampling.
a = np.array([-100, 179, 180, 500, 800, 801, 1200], dtype=np.int16)
visible = (a >= low) & (a <= high)
assert visible.tolist() == [False, False, True, True, True, False, False]

# Source-boundary case must keep the threshold edge visible.
f2 = vtk.vtkPiecewiseFunction()
low2, high2 = data_min, data_max
pts2 = [(low2, 1.0), (high2, 1.0)]
for x, y in pts2:
    f2.AddPoint(x, y)
assert f2.GetValue(data_min) > 0.99
assert f2.GetValue(data_max) > 0.99

print('density threshold rendering regression test passed')
