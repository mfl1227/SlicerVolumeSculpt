import vtk

path = [(10, 10), (20, 14), (30, 22)]
current = (40, 30)
start = path[0]

path_points = vtk.vtkPoints()
for x, y in path + [current]:
    path_points.InsertNextPoint(float(x), float(y), 0.0)
path_lines = vtk.vtkCellArray()
path_lines.InsertNextCell(path_points.GetNumberOfPoints())
for i in range(path_points.GetNumberOfPoints()):
    path_lines.InsertCellPoint(i)

closure_points = vtk.vtkPoints()
closure_points.InsertNextPoint(float(current[0]), float(current[1]), 0.0)
closure_points.InsertNextPoint(float(start[0]), float(start[1]), 0.0)
closure_lines = vtk.vtkCellArray()
closure_lines.InsertNextCell(2)
closure_lines.InsertCellPoint(0)
closure_lines.InsertCellPoint(1)

assert path_points.GetNumberOfPoints() == 4
assert path_lines.GetNumberOfCells() == 1
assert closure_points.GetPoint(0)[:2] == (40.0, 30.0)
assert closure_points.GetPoint(1)[:2] == (10.0, 10.0)
assert closure_lines.GetNumberOfCells() == 1
print('live closure overlay regression test passed')
