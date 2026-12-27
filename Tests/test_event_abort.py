import vtk

# Regression test for the interaction strategy used by Volume Sculpt V1.0.6:
# a high-priority observer can process a left-drag event and abort lower-priority
# camera observers, while a non-sculpt mouse-move can pass through.
obj = vtk.vtkObject()
log = []
state = {"abort": True}
holder = {}

def camera_observer(caller, event):
    log.append("camera")

def sculpt_observer(caller, event):
    log.append("sculpt")
    command = caller.GetCommand(holder["tag"])
    command.AbortFlagOff()
    if state["abort"]:
        command.AbortFlagOn()

obj.AddObserver(vtk.vtkCommand.ModifiedEvent, camera_observer, 0.0)
holder["tag"] = obj.AddObserver(vtk.vtkCommand.ModifiedEvent, sculpt_observer, 100.0)

obj.Modified()
assert log == ["sculpt"], log

log.clear()
state["abort"] = False
obj.Modified()
assert log == ["sculpt", "camera"], log

print("event abort regression test passed")
