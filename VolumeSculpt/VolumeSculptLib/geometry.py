import math
import numpy as np
import vtk
from vtk.util import numpy_support


def _point_line_distance(point, start, end):
    px, py = point
    x1, y1 = start
    x2, y2 = end
    dx = x2 - x1
    dy = y2 - y1
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / denom
    t = max(0.0, min(1.0, t))
    qx = x1 + t * dx
    qy = y1 + t * dy
    return math.hypot(px - qx, py - qy)


def _rdp(points, epsilon):
    if len(points) < 3:
        return list(points)
    start = points[0]
    end = points[-1]
    max_distance = -1.0
    max_index = 0
    for index in range(1, len(points) - 1):
        distance = _point_line_distance(points[index], start, end)
        if distance > max_distance:
            max_distance = distance
            max_index = index
    if max_distance > epsilon:
        left = _rdp(points[: max_index + 1], epsilon)
        right = _rdp(points[max_index:], epsilon)
        return left[:-1] + right
    return [start, end]


def simplify_polyline(points, min_distance_px=2.5, epsilon_px=1.5, max_points=96):
    """Simplify the traced arc, keeping both ends of the live closing line."""
    if not points:
        return []
    filtered = [tuple(points[0])]
    for p in points[1:-1]:
        if math.hypot(p[0] - filtered[-1][0], p[1] - filtered[-1][1]) >= min_distance_px:
            filtered.append(tuple(p))
    # The release point bypasses the sampling filter. Closing before RDP
    # would turn it into an interior vertex that RDP could discard.
    end = tuple(points[-1])
    if end != filtered[-1]:
        filtered.append(end)
    simplified = _rdp(filtered, epsilon_px)
    if len(simplified) > 1 and simplified[-1] == simplified[0]:
        simplified.pop()  # the frustum builder closes the loop itself
    if len(simplified) > max_points:
        indices = np.linspace(0, len(simplified) - 1, max_points, dtype=int)
        simplified = [simplified[i] for i in indices]
    return simplified


def build_closed_frustum(near_points, far_points):
    """Create a watertight polydata frustum from matched near/far polygon points."""
    if len(near_points) != len(far_points) or len(near_points) < 3:
        raise ValueError("Need at least 3 matched near/far points")
    n = len(near_points)
    points = vtk.vtkPoints()
    for p in near_points:
        points.InsertNextPoint(float(p[0]), float(p[1]), float(p[2]))
    for p in far_points:
        points.InsertNextPoint(float(p[0]), float(p[1]), float(p[2]))

    polys = vtk.vtkCellArray()

    # Near cap (reverse winding)
    near_poly = vtk.vtkPolygon()
    near_poly.GetPointIds().SetNumberOfIds(n)
    for i in range(n):
        near_poly.GetPointIds().SetId(i, n - 1 - i)
    polys.InsertNextCell(near_poly)

    # Far cap
    far_poly = vtk.vtkPolygon()
    far_poly.GetPointIds().SetNumberOfIds(n)
    for i in range(n):
        far_poly.GetPointIds().SetId(i, n + i)
    polys.InsertNextCell(far_poly)

    # Side walls
    for i in range(n):
        j = (i + 1) % n
        quad = vtk.vtkQuad()
        quad.GetPointIds().SetId(0, i)
        quad.GetPointIds().SetId(1, j)
        quad.GetPointIds().SetId(2, n + j)
        quad.GetPointIds().SetId(3, n + i)
        polys.InsertNextCell(quad)

    polydata = vtk.vtkPolyData()
    polydata.SetPoints(points)
    polydata.SetPolys(polys)

    triangulate = vtk.vtkTriangleFilter()
    triangulate.SetInputData(polydata)
    triangulate.PassLinesOff()
    triangulate.PassVertsOff()
    triangulate.Update()

    clean = vtk.vtkCleanPolyData()
    clean.SetInputConnection(triangulate.GetOutputPort())
    clean.Update()

    output = vtk.vtkPolyData()
    output.DeepCopy(clean.GetOutput())
    return output


def transform_polydata(polydata, matrix4x4):
    transform = vtk.vtkTransform()
    transform.SetMatrix(matrix4x4)
    filt = vtk.vtkTransformPolyDataFilter()
    filt.SetTransform(transform)
    filt.SetInputData(polydata)
    filt.Update()
    output = vtk.vtkPolyData()
    output.DeepCopy(filt.GetOutput())
    return output


def polydata_to_mask(polydata_in_image_coordinates, extent, shape_kji, origin=(0.0, 0.0, 0.0), spacing=(1.0, 1.0, 1.0)):
    """Rasterize a closed surface to a boolean KJI mask using vtkPolyDataToImageStencil."""
    stencil = vtk.vtkPolyDataToImageStencil()
    stencil.SetInputData(polydata_in_image_coordinates)
    stencil.SetOutputWholeExtent(*extent)
    stencil.SetOutputOrigin(*origin)
    stencil.SetOutputSpacing(*spacing)
    stencil.Update()

    to_image = vtk.vtkImageStencilToImage()
    to_image.SetInputConnection(stencil.GetOutputPort())
    to_image.SetInsideValue(1)
    to_image.SetOutsideValue(0)
    to_image.SetOutputScalarTypeToUnsignedChar()
    to_image.Update()

    vtk_array = to_image.GetOutput().GetPointData().GetScalars()
    arr = numpy_support.vtk_to_numpy(vtk_array)
    mask = arr.reshape(shape_kji).astype(bool, copy=False)
    return mask
