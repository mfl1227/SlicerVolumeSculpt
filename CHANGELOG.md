# Volume Sculpt changelog

## 1.1.0-rc.2 — extension catalog candidate

- Set the public contributor handle to mfl1227 and add catalog metadata.
- Demonstrate both lasso modes with CTChest in 3D Slicer 5.12.4.
- Keep the preview, mask editing and segment export algorithms unchanged from RC1.

## 1.1.0-rc.1 — local release candidate

- Keep common actions visible and collapse rendering and export options under Advanced. Show the active export rule and highlight the selected lasso mode.
- Fix CT preview intensity range, align the cyan closing edge with the applied cut, and cancel stale strokes on viewport or layout changes.
- Restore rendering and observers when leaving, switching or rebuilding. Roll back failed initialization and remove intermediate nodes after failed exports.
- Support full-range 8- and 16-bit inputs with a wider preview. Reject unsupported transforms and unsafe intensity ranges.
- Include the module icon, version and loaded path, bilingual instructions, and an offline macOS package for Slicer 5.12.3 revision 34627.

## V1.0.10

- Added mouse-wheel adjustment for every rendering slider in the module:
  - Shift
  - Overall opacity
  - Threshold minimum
  - Threshold maximum
- One standard wheel notch changes the hovered slider by one `singleStep` (for CT threshold/Shift this is normally 1 HU; overall opacity uses 0.05).
- Wheel filtering is installed on the complete `ctkSliderWidget`, including its slider track/handle and numeric field.
- Reworked lasso drawing performance:
  - The live yellow path and cyan closing line are now drawn in transparent Qt overlays above the 3D view.
  - MouseMove no longer calls `vtkRenderWindow.Render()` during normal tracing, so heavy CTA threshold rendering is not re-rendered for every lasso update.
  - The persistent yellow path is drawn incrementally instead of rebuilding the full polyline on every event.
  - The cyan closing line remains live and uses the same final straight closing edge as the actual cut.
- Kept the previous VTK 2D overlay as an automatic compatibility fallback if the Qt overlay cannot be created on a specific Slicer build.
- Preserved S + left-drag sculpting, normal Slicer camera controls, Density Threshold Rendering, Shift/Opacity adjustment, Undo/Redo, and Create Segment behavior.

## V1.0.9

- Added live Density Threshold Rendering with user-adjustable minimum and maximum source intensities.
- CT threshold values are interpreted directly in source scalar units (normally HU).
- Threshold mode makes values outside the selected range transparent in the VolumeSculpt Preview.
- Shift is disabled/reset while threshold mode is active so the threshold remains numerically exact.
- Overall opacity remains available during threshold rendering.
- Create Segment exports the exact numeric threshold range intersected with the current sculpt mask when both threshold rendering and VR-opacity filtering are enabled.

## V1.0.8

- Improved lasso responsiveness and added the live straight closing/cutting edge.
