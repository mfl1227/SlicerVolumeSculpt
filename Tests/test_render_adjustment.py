import vtk


def nodes_piecewise(f):
    out=[]
    for i in range(f.GetSize()):
        v=[0.0,0.0,0.5,0.0]
        f.GetNodeValue(i,v)
        out.append(tuple(v))
    return out


def nodes_color(f):
    out=[]
    for i in range(f.GetSize()):
        v=[0.0,0.0,0.0,0.0,0.5,0.0]
        f.GetNodeValue(i,v)
        out.append(tuple(v))
    return out


opacity=vtk.vtkPiecewiseFunction()
opacity.AddPoint(-1000,0.0)
opacity.AddPoint(-100,0.0)
opacity.AddPoint(100,0.5)
opacity.AddPoint(1000,1.0)
color=vtk.vtkColorTransferFunction()
color.AddRGBPoint(-1000,0,0,0)
color.AddRGBPoint(-100,0.2,0.2,0.2)
color.AddRGBPoint(100,0.8,0.5,0.3)
color.AddRGBPoint(1000,1,1,1)
base_o=nodes_piecewise(opacity)
base_c=nodes_color(color)
shift=150.0
scale=1.5
opacity.RemoveAllPoints()
for i,(x,y,m,s) in enumerate(base_o):
    xx=x+shift if 0<i<len(base_o)-1 else x
    opacity.AddPoint(xx,min(max(y*scale,0),1),m,s)
color.RemoveAllPoints()
for i,(x,r,g,b,m,s) in enumerate(base_c):
    xx=x+shift if 0<i<len(base_c)-1 else x
    color.AddRGBPoint(xx,r,g,b,m,s)
new_o=nodes_piecewise(opacity)
new_c=nodes_color(color)
assert new_o[0][0] == base_o[0][0]
assert new_o[-1][0] == base_o[-1][0]
assert abs(new_o[1][0]-(base_o[1][0]+shift)) < 1e-6
assert abs(new_o[2][0]-(base_o[2][0]+shift)) < 1e-6
assert abs(new_o[2][1]-0.75) < 1e-6
assert new_o[-1][1] == 1.0
assert new_c[0][0] == base_c[0][0]
assert abs(new_c[1][0]-(base_c[1][0]+shift)) < 1e-6
assert new_c[-1][0] == base_c[-1][0]
print('render adjustment regression test passed')
