# Volume Sculpt 1.1.0-rc.2

Draw a lasso directly on a 3D volume rendering in [3D Slicer](https://www.slicer.org/). Release to cut away the selected region or keep only what is inside. Rotate and repeat on a separate preview. Your original scan stays unchanged.

[中文说明](README_CN.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE.txt) · Contributor **mfl1227**

![A stepped lasso on a head CT and the rotated volume after removing the selected region](Docs/HeadSteps.png)

### Cut along a freehand path

The left panel shows the stroke on a volume rendering. The yellow trace and straight cyan edge enclose the region to remove. The right panel shows the **same preview after the cut and a camera rotation**. The side opening and wave below use different strokes on the same head CT.

| Side opening | Curved cut |
|---|---|
| [![An asymmetric opening in the head rendering](Docs/HeadNotch.png)](Docs/HeadNotch.png) | [![Wave-shaped cut](Docs/HeadWave.png)](Docs/HeadWave.png) |

These are actual Slicer captures from a display copy of **CTBrain** in the public [CT-MR Brain sample](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/6a5b6caccb76576a863beb095e3bfb910c50ca78f4c9bf043aa42f976cfa53d1). For display we kept the largest connected region above −350, smoothed within slices and linearly interpolated the slice spacing from 2.528 to 0.506 mm. Interpolation does not add acquired detail. A custom color and opacity mapping distinguishes bone and soft tissue. The data preparation and camera movements are separate from the lasso operation. No scan files are included.

### Remove part of the rib cage

![Remove inside on CTChest. The yellow path and cyan closing edge define the cut on the left. The rotated preview on the right reveals the depth of the cut.](Docs/Remove.png)

## Try it with CTChest

1. In **Sample Data**, download **CTChest**. Open **Volume Sculpt** under **Segmentation**, choose the volume and click **Initialize preview**.
2. Choose **Remove inside**. Hold **S** and drag the left mouse button directly over the ribs in the first visible 3D view. The yellow line follows the pointer. The cyan line closes the loop.
3. Release the mouse. The cut passes through the volume along the viewing direction, including structures hidden behind the visible surface. Drag without S to rotate and inspect the back. Use **Undo** or **Redo** to review the change.
4. Click **Reset mask** and choose **Keep inside** to try the inverse operation. **Reset rendering** changes the appearance without resetting the mask.

![Keep inside on CTChest. The rotated preview shows the retained ribs and the depth of the cut.](Docs/Direct.png)

## Install the candidate

Save your scene before restarting. Download and unpack the source into a permanent folder. In **Settings → Modules → Additional module paths**, add the inner **VolumeSculpt** folder containing VolumeSculpt.py, VolumeSculptLib and Resources. Restart Slicer. Disable any earlier copy first. Remove that path and restart to uninstall. The module uses Slicer's built-in Volume Rendering and Segmentations modules and requires no extra extension or pip package.

The screenshots were captured on 3D Slicer 5.12.4 for macOS (revision 34645, amd64). This is a release candidate. Other platforms and Preview builds have not yet been verified.

## Inspect the result and export

| Drawing on the rendering | Preview after release |
|---|---|
| [![Keep inside during a stroke](Docs/Lasso.png)](Docs/Lasso.png) | [![The retained volume rendering](Docs/Keep.png)](Docs/Keep.png) |

The example above uses **Advanced → Density threshold** with a range of 208–1600 on CTChest. Adjust the range for your data. Normal mode scales opacity from 0 to 2. Threshold mode uses absolute opacity from 0 to 1 and disables Shift.

Read the **Export** line before clicking **Create Segment**. With filtering off, the entire retained mask is exported. In normal mode the optional filter uses the scalar opacity function (default minimum 0.020), excluding gradient opacity and ray compositing. In threshold mode it uses the inclusive source intensity interval. Values are HU only on appropriately calibrated CT data.

![Optional export of the retained CTChest voxels as a segment](Docs/Segment.png)

Open the result in **Segment Editor** to inspect, edit and save it. Export **before** changing or rebuilding the source. Changing the source data or geometry can invalidate the unexported mask and undo history.

## Limits and sample data

Redraw a stroke if the view resizes. After switching to a slice-only layout, return to 3D and enable Sculpt mode again. Nonlinear parent transforms are unsupported. Full-range 8- or 16-bit inputs need additional preview memory. Inputs without a safe hidden value are rejected. The VTK overlay fallback may be slower than the Qt overlay.

The chest views are real Slicer captures of [CTChest](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/4507b664690840abb6cb9af2d919377ffc4ef75b167cb6fd0f747befdb12e38e) from [SlicerTestingData](https://github.com/Slicer/SlicerTestingData). In both chest comparisons, the camera moves 20° horizontally and 6° upward after the cut to show its depth. The full interface screenshots keep the camera fixed for a direct comparison. Each mode was demonstrated separately. The segment is shown in teal. We also tested [CTACardio](https://github.com/Slicer/SlicerTestingData/releases/download/SHA256/3b0d4eb1a7d8ebb0c5a89cc0504640f76a030b4e869e33ff34c564c3d3b88ad2). No source scans are bundled.

For research and education. This software has not been validated for clinical decision-making.
