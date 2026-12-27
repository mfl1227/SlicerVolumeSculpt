import logging
import math
import time

import numpy as np
import ctk
import qt
import slicer
import vtk

from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

from VolumeSculptLib.geometry import (
    simplify_polyline,
    build_closed_frustum,
    transform_polydata,
    polydata_to_mask,
)


__version__ = "1.1.0-rc.2"
CONTRIBUTORS = "mfl1227"
DESCRIPTION = "Draw a lasso on a 3D volume rendering to keep or remove voxels. Review the result in an independent preview and export an editable segment."


class _SliderWheelEventFilter(qt.QObject):
    """Make a ctkSliderWidget respond to the mouse wheel anywhere over the control.

    One standard wheel notch changes the owning slider by one singleStep.  High-resolution
    wheel/trackpad deltas are accumulated until a complete notch has been reached so the
    control does not become hypersensitive.
    """

    def __init__(self, sliderWidget, parent=None):
        qt.QObject.__init__(self, parent)
        self.sliderWidget = sliderWidget
        self.accumulatedDelta = 0.0

    def eventFilter(self, watched, event):
        try:
            if event.type() != qt.QEvent.Wheel:
                return False
            if not bool(self.sliderWidget.enabled):
                return False

            delta = 0.0
            try:
                delta = float(event.angleDelta().y())
            except Exception:
                try:
                    delta = float(event.delta())
                except Exception:
                    delta = 0.0
            if abs(delta) < 1e-9:
                return False

            self.accumulatedDelta += delta
            steps = int(self.accumulatedDelta / 120.0)
            if steps == 0:
                # Some devices report smaller discrete deltas but never sum exactly to 120.
                # Keep accumulating rather than changing the value on every pixel-scroll event.
                event.accept()
                return True
            self.accumulatedDelta -= steps * 120.0

            singleStep = float(self.sliderWidget.singleStep)
            value = float(self.sliderWidget.value) + steps * singleStep
            value = max(float(self.sliderWidget.minimum), min(float(self.sliderWidget.maximum), value))
            self.sliderWidget.value = value
            event.accept()
            return True
        except Exception:
            logging.exception("Volume Sculpt slider wheel handling failed")
            return False


class VolumeSculpt(ScriptedLoadableModule):
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Volume Sculpt"
        self.parent.categories = ["Segmentation"]
        self.parent.dependencies = ["VolumeRendering", "Segmentations"]
        self.parent.contributors = [CONTRIBUTORS]
        self.parent.helpText = (
            f"<b>Volume Sculpt V{__version__}</b><br>{DESCRIPTION}<br>"
            "Initialize a preview, then hold S and drag the left mouse button in the first 3D view. "
            "Check the export rule before creating a segment. The source volume is preserved."
        )
        self.parent.acknowledgementText = "For research and education. Not validated for clinical decision-making."


class VolumeSculptWidget(ScriptedLoadableModuleWidget):
    def setup(self):
        ScriptedLoadableModuleWidget.setup(self)

        # In Slicer developer mode the built-in Reload & Test section can take
        # substantial vertical space. Keep it available but collapsed by default.
        if hasattr(self, "reloadCollapsibleButton"):
            self.reloadCollapsibleButton.collapsed = True

        self.volumeNode = None
        self._ownedPreviewNodes = []
        self._sourceObservers = []
        self._resumePreview = False
        self.previewNode = None
        self.originalVRDisplayNode = None
        self.previewVRDisplayNode = None
        self.originalVRWasVisible = False
        self.mask = None
        self.maskShape = None
        self.hiddenValue = None
        # Baseline volume-rendering transfer functions for non-destructive, live display tuning.
        self.renderBaselineScalarOpacity = []
        self.renderBaselineColor = []
        self.renderShift = 0.0
        self.renderOpacityScale = 1.0
        self._unclampedOpacity = None
        # Optional hard density-range rendering. For CT this is an HU range.
        self.thresholdRenderingEnabled = False
        self.thresholdMinimum = 0.0
        self.thresholdMaximum = 0.0
        self.renderDataMinimum = 0.0
        self.renderDataMaximum = 0.0
        self.renderDataIsInteger = True
        self.undoStack = []
        self.redoStack = []
        self.maxUndo = 6

        self.interactor = None
        self.interactorStyle = None
        self.cameraWidget = None
        self.cameraRightDragRemapped = False
        # V1.0.6 interaction: hold S while left-dragging to sculpt.
        # Ordinary left-drag remains Slicer camera rotation.
        self.sculptKey = "s"
        self.sculptKeyDown = False
        self.observerTags = []
        self.observerCallbacks = []
        self.drawing = False
        self.lassoPoints = []
        self.lassoCurrentPoint = None
        # High-response tracing. V1.0.10 draws the live contour in a transparent Qt
        # overlay above the 3D widget, so MouseMove no longer forces the expensive
        # Volume Rendering window to re-render. The older VTK overlay remains only as
        # a compatibility fallback if Qt overlay creation fails on a particular build.
        self.traceMinDistancePx = 1.0
        self.overlayTargetFps = 60.0
        self.overlayLastRenderTime = 0.0
        self.originalDesiredUpdateRate = None
        self.threeDView = None
        self.qtOverlayFailed = False
        self.qtPathLabel = None
        self.qtClosureLabel = None
        self.qtPathPixmap = None
        self.qtClosurePixmap = None
        self.qtOverlayWidgetWidth = 0
        self.qtOverlayWidgetHeight = 0
        self.qtOverlayRenderWidth = 0
        self.qtOverlayRenderHeight = 0
        self.qtLastPathPoint = None
        self.qtPathDrawnCount = 0
        self.sliderWheelFilters = []
        self.overlayActor = None
        self.overlayMapper = None
        self.overlayPolyData = None
        self.overlayPoints = None
        self.overlayLines = None
        self.closureActor = None
        self.closureMapper = None
        self.closurePolyData = None
        self.closurePoints = None
        self.closureLines = None
        self.activeRenderer = None

        versionLabel = qt.QLabel(f"<b>Volume Sculpt V{__version__}</b>")
        versionLabel.setObjectName("VolumeSculptVersion")
        versionLabel.toolTip = f"Loaded from {__file__}"
        self.layout.addWidget(versionLabel)

        inputLayout = qt.QFormLayout()
        self.layout.addLayout(inputLayout)
        self.volumeSelector = slicer.qMRMLNodeComboBox()
        self.volumeSelector.nodeTypes = ["vtkMRMLScalarVolumeNode"]
        self.volumeSelector.selectNodeUponCreation = False
        self.volumeSelector.addEnabled = False
        self.volumeSelector.removeEnabled = False
        self.volumeSelector.noneEnabled = True
        self.volumeSelector.showHidden = False
        self.volumeSelector.showChildNodeTypes = False
        self.volumeSelector.setMRMLScene(slicer.mrmlScene)
        self.volumeSelector.toolTip = "Source scalar volume. The source node is never modified."
        inputLayout.addRow("Source volume:", self.volumeSelector)

        self.initializeButton = qt.QPushButton("Initialize preview")
        self.initializeButton.toolTip = "Clone the source volume and copy its current volume-rendering transfer function."
        inputLayout.addRow(self.initializeButton)

        self.layout.addWidget(qt.QLabel("<b>Lasso</b>"))
        sculptLayout = qt.QFormLayout()
        self.layout.addLayout(sculptLayout)
        operationRow = qt.QHBoxLayout()
        self.operationGroup = qt.QButtonGroup(self.parent)
        self.keepButton = qt.QPushButton("Keep inside")
        self.removeButton = qt.QPushButton("Remove inside")
        for button in (self.keepButton, self.removeButton):
            button.checkable = True
            self.operationGroup.addButton(button)
            operationRow.addWidget(button)
        self.keepButton.checked = True
        sculptLayout.addRow(operationRow)

        self.liveClosureCheckBox = qt.QCheckBox("Show live closing line")
        self.liveClosureCheckBox.checked = True
        self.liveClosureCheckBox.toolTip = (
            "While drawing, show a straight line from the current cursor position back to the lasso start. "
            "This is the same closing edge that will be used when the lasso is applied, so it can be used "
            "as a fast straight cutting edge."
        )
        sculptLayout.addRow(self.liveClosureCheckBox)

        self.trackingCombo = qt.QComboBox()
        self.trackingCombo.addItems(["Responsive", "Fine contour", "Maximum performance"])
        self.trackingCombo.currentIndex = 0
        self.trackingCombo.toolTip = (
            "Controls live path sampling density. Volume Sculpt draws the line in a separate Qt overlay, so tracing "
            "does not normally re-render the 3D volume. Fine contour samples more densely; Maximum performance "
            "stores fewer points on very fast mouse movement."
        )
        sculptLayout.addRow("Path tracking:", self.trackingCombo)

        self.lassoButton = qt.QPushButton("Sculpt mode OFF")
        self.lassoButton.checkable = True
        self.lassoButton.toolTip = (
            "Keep this mode active while working. Hold S + left-drag to draw/apply a lasso. "
            "Without S, all standard Slicer 3D mouse controls remain unchanged: left-drag rotates, "
            "right-drag zooms, middle-drag pans, and the mouse wheel zooms."
        )
        self.shortcutLabel = qt.QLabel("S + left-drag")
        self.shortcutLabel.enabled = False
        modeRow = qt.QHBoxLayout()
        modeRow.addWidget(self.lassoButton)
        modeRow.addWidget(self.shortcutLabel)
        sculptLayout.addRow(modeRow)

        undoRow = qt.QHBoxLayout()
        self.undoButton = qt.QPushButton("Undo")
        self.redoButton = qt.QPushButton("Redo")
        self.resetButton = qt.QPushButton("Reset mask")
        undoRow.addWidget(self.undoButton)
        undoRow.addWidget(self.redoButton)
        undoRow.addWidget(self.resetButton)
        sculptLayout.addRow(undoRow)

        self.advancedBox = ctk.ctkCollapsibleButton()
        self.advancedBox.text = "Advanced"
        renderLayout = qt.QFormLayout(self.advancedBox)
        renderLayout.addRow(qt.QLabel("<b>Rendering</b>"))
        self.shiftSlider = ctk.ctkSliderWidget()
        self.shiftSlider.minimum = -1000.0
        self.shiftSlider.maximum = 1000.0
        self.shiftSlider.singleStep = 1.0
        self.shiftSlider.decimals = 0
        self.shiftSlider.value = 0.0
        self.shiftSlider.enabled = False
        self.shiftSlider.toolTip = (
            "Live intensity shift, equivalent in purpose to Volume Rendering > Display > Shift. "
            "It moves all inner scalar-opacity and color transfer-function control points while "
            "leaving their first and last points fixed. Mouse wheel over the control changes it by one step."
        )
        renderLayout.addRow("Shift", self.shiftSlider)

        self.renderOpacitySlider = ctk.ctkSliderWidget()
        self.renderOpacitySlider.minimum = 0.0
        self.renderOpacitySlider.maximum = 2.0
        self.renderOpacitySlider.singleStep = 0.05
        self.renderOpacitySlider.decimals = 2
        self.renderOpacitySlider.value = 1.0
        self.renderOpacitySlider.enabled = False
        self.renderOpacitySlider.toolTip = (
            "Multiply the scalar-opacity transfer function in real time. "
            "Normal mode: 0–2 times the original opacity. Density threshold: 0–1 absolute opacity. Mouse wheel changes it by one step."
        )
        sculptLayout.addRow("Overall opacity", self.renderOpacitySlider)

        self.thresholdRenderingCheckBox = qt.QCheckBox("Density threshold")
        self.thresholdRenderingCheckBox.checked = False
        self.thresholdRenderingCheckBox.enabled = False
        self.thresholdRenderingCheckBox.toolTip = (
            "Render only voxels whose source intensity falls inside the selected numeric range. "
            "For CT volumes these values are HU. The source volume and sculpt mask are not modified."
        )
        renderLayout.addRow(self.thresholdRenderingCheckBox)

        self.thresholdMinSlider = ctk.ctkSliderWidget()
        self.thresholdMinSlider.minimum = -1024.0
        self.thresholdMinSlider.maximum = 3071.0
        self.thresholdMinSlider.singleStep = 1.0
        self.thresholdMinSlider.decimals = 0
        self.thresholdMinSlider.value = 0.0
        self.thresholdMinSlider.enabled = False
        self.thresholdMinSlider.toolTip = "Minimum visible source intensity (HU for CT). Mouse wheel over the control changes it by one step."
        renderLayout.addRow("Minimum", self.thresholdMinSlider)

        self.thresholdMaxSlider = ctk.ctkSliderWidget()
        self.thresholdMaxSlider.minimum = -1024.0
        self.thresholdMaxSlider.maximum = 3071.0
        self.thresholdMaxSlider.singleStep = 1.0
        self.thresholdMaxSlider.decimals = 0
        self.thresholdMaxSlider.value = 1000.0
        self.thresholdMaxSlider.enabled = False
        self.thresholdMaxSlider.toolTip = "Maximum visible source intensity (HU for CT). Mouse wheel over the control changes it by one step."
        renderLayout.addRow("Maximum", self.thresholdMaxSlider)

        self.resetRenderingButton = qt.QPushButton("Reset rendering")
        self.resetRenderingButton.enabled = False
        self.resetRenderingButton.toolTip = "Disable density threshold, reset Shift to 0 and opacity to 1.00. The sculpt mask is unchanged."
        renderLayout.addRow(self.resetRenderingButton)

        renderLayout.addRow(qt.QLabel("<b>Segment options</b>"))
        self.segmentNameEdit = qt.QLineEdit("VolumeSculpt segment")
        renderLayout.addRow("Name", self.segmentNameEdit)

        self.useOpacityCheckBox = qt.QCheckBox()
        self.useOpacityCheckBox.checked = True
        self.useOpacityCheckBox.toolTip = (
            "Off: export the full sculpt mask. On: filter by the exact source range in density "
            "mode or by scalar opacity in normal mode. Gradient opacity and ray compositing are excluded."
        )
        renderLayout.addRow(self.useOpacityCheckBox)

        self.opacityThresholdSpin = qt.QDoubleSpinBox()
        self.opacityThresholdSpin.minimum = 0.0
        self.opacityThresholdSpin.maximum = 1.0
        self.opacityThresholdSpin.singleStep = 0.01
        self.opacityThresholdSpin.decimals = 3
        self.opacityThresholdSpin.value = 0.02
        renderLayout.addRow("Min. scalar opacity", self.opacityThresholdSpin)

        self.hidePreviewAfterSegment = qt.QCheckBox("Hide preview after export")
        self.hidePreviewAfterSegment.checked = True
        renderLayout.addRow(self.hidePreviewAfterSegment)
        self.layout.addWidget(self.advancedBox)
        self.advancedBox.collapsed = True

        self.exportSummary = qt.QLabel()
        self.exportSummary.wordWrap = True
        self.exportSummary.toolTip = "Export uses the retained mask and the filter shown here. Ranges include both endpoints."
        self.layout.addWidget(self.exportSummary)
        self.createSegmentButton = qt.QPushButton("Create Segment")
        self.createSegmentButton.enabled = False
        self.layout.addWidget(self.createSegmentButton)

        # Use Slicer's palette in both light and dark themes. Keep borders and
        # padding identical across states so a toggle cannot resize the 3D view.
        actionStyle = """
            QPushButton {
                border: 1px solid palette(mid);
                border-radius: 4px;
                padding: 4px 6px;
                background-color: palette(button);
            }
            QPushButton:enabled:checked, QPushButton#VolumeSculptExport:enabled {
                background-color: palette(highlight);
                color: palette(highlighted-text);
            }
            QPushButton:enabled:hover, QPushButton:focus { border-color: palette(text); }
            QPushButton:enabled:pressed, QPushButton#VolumeSculptExport:pressed {
                background-color: palette(dark);
                color: palette(bright-text);
            }
        """
        self.createSegmentButton.setObjectName("VolumeSculptExport")
        for action in (self.keepButton, self.removeButton, self.lassoButton, self.createSegmentButton):
            action.setStyleSheet(actionStyle)

        self.statusLabel = qt.QLabel("Select a scalar volume and initialize the preview.")
        self.statusLabel.wordWrap = True
        self.layout.addWidget(self.statusLabel)
        self.layout.addStretch(1)

        self.volumeSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onVolumeChanged)
        self.initializeButton.connect("clicked()", self.initializePreview)
        self.lassoButton.connect("toggled(bool)", self.onLassoToggled)
        self.trackingCombo.connect("currentIndexChanged(int)", self.onTrackingModeChanged)
        self.liveClosureCheckBox.connect("toggled(bool)", self.onLiveClosureToggled)
        self.undoButton.connect("clicked()", self.undo)
        self.redoButton.connect("clicked()", self.redo)
        self.resetButton.connect("clicked()", self.resetMask)
        self.shiftSlider.connect("valueChanged(double)", self.onRenderingAdjustmentChanged)
        self.renderOpacitySlider.connect("valueChanged(double)", self.onRenderingAdjustmentChanged)
        self.thresholdRenderingCheckBox.connect("toggled(bool)", self.onThresholdRenderingToggled)
        self.thresholdMinSlider.connect("valueChanged(double)", self.onThresholdMinimumChanged)
        self.thresholdMaxSlider.connect("valueChanged(double)", self.onThresholdMaximumChanged)
        self.resetRenderingButton.connect("clicked()", self.resetRenderingAdjustment)
        self.useOpacityCheckBox.connect("toggled(bool)", self._updateExportSummary)
        self.opacityThresholdSpin.connect("valueChanged(double)", self._updateExportSummary)
        self.createSegmentButton.connect("clicked()", self.createSegment)

        # Mouse-wheel stepping for every ctk slider in this module. Install the
        # filter on the composite widget and all of its Qt child controls so the
        # wheel works over the trough, handle, and numeric spin box alike.
        for sliderWidget in (
            self.shiftSlider,
            self.renderOpacitySlider,
            self.thresholdMinSlider,
            self.thresholdMaxSlider,
        ):
            self._installWheelSupport(sliderWidget)

        scene = slicer.mrmlScene
        self._sceneObservers = [
            scene.AddObserver(scene.StartCloseEvent, self._onSceneClose),
            scene.AddObserver(scene.NodeRemovedEvent, self._onNodeRemoved),
        ]
        self._layoutManager = slicer.app.layoutManager()
        if self._layoutManager:
            self._layoutManager.connect("layoutChanged(int)", self._onLayoutChanged)
        self.onTrackingModeChanged(self.trackingCombo.currentIndex)
        self._updateButtons()

    def _installWheelSupport(self, sliderWidget):
        wheelFilter = _SliderWheelEventFilter(sliderWidget, self.parent)
        self.sliderWheelFilters.append(wheelFilter)
        targets = [sliderWidget]
        try:
            targets.extend(list(sliderWidget.findChildren(qt.QWidget)))
        except Exception:
            pass
        seen = set()
        for target in targets:
            try:
                key = id(target)
                if key in seen:
                    continue
                seen.add(key)
                target.installEventFilter(wheelFilter)
            except Exception:
                logging.exception("Could not install mouse-wheel support on a slider child")

    def onTrackingModeChanged(self, index):
        # The contour itself is simplified again before 3D rasterization. These
        # settings mainly control how densely the cursor path is stored. In the normal
        # Qt-overlay path they do not trigger a 3D Volume Rendering redraw.
        if index == 1:  # Fine contour
            self.traceMinDistancePx = 0.75
            self.overlayTargetFps = 60.0
        elif index == 2:  # Maximum performance
            self.traceMinDistancePx = 2.5
            self.overlayTargetFps = 30.0
        else:  # Responsive
            self.traceMinDistancePx = 1.0
            self.overlayTargetFps = 60.0

    def onLiveClosureToggled(self, checked):
        if self.drawing:
            self._updateOverlay(forceRender=True)

    def _firstVisible3DView(self):
        # Layout managers can retain widgets even in a slice-only layout.
        manager = self._layoutManager
        if manager:
            for index in range(manager.threeDViewCount):
                widget = manager.threeDWidget(index)
                if widget and widget.mrmlViewNode() and widget.mrmlViewNode().IsMappedInLayout():
                    return widget.threeDView()
        return None

    def _onLayoutChanged(self, layout):
        # The previous interactor may survive in a hidden view. Never apply
        # points collected under a different camera or layout.
        if not self.lassoButton.checked:
            return
        self.deactivateLasso()
        if self.previewNode and self._firstVisible3DView():
            self.lassoButton.checked = True
        else:
            self.statusLabel.text = "No 3D view. Return to a 3D layout and re-enable sculpt mode."

    def cleanup(self):
        if self._layoutManager:
            self._layoutManager.disconnect("layoutChanged(int)", self._onLayoutChanged)
            self._layoutManager = None
        for tag in self._sceneObservers:
            slicer.mrmlScene.RemoveObserver(tag)
        self._sceneObservers.clear()
        self._endPreview()
        self.volumeNode = None

    def _onSceneClose(self, scene, event):
        self._endPreview()
        self.volumeNode = None
        self._updateButtons()

    @vtk.calldata_type(vtk.VTK_OBJECT)
    def _onNodeRemoved(self, scene, event, node):
        if not node or scene.IsClosing():
            return
        if node is self.volumeNode:
            self.onVolumeChanged(None)
        elif node is self.previewNode or node is self.previewVRDisplayNode:
            self._endPreview()

    def enter(self):
        self._updateButtons()
        if self.mask is not None and self.previewNode:
            if self._resumePreview:
                self._resumePreview = False
                if self.originalVRDisplayNode and self.originalVRDisplayNode.GetScene():
                    self.originalVRDisplayNode.SetVisibility(False)
                self.previewVRDisplayNode.SetVisibility(True)
            if not self.lassoButton.checked:
                self.lassoButton.checked = True

    def exit(self):
        self.deactivateLasso()
        if self.previewVRDisplayNode and self.previewVRDisplayNode.GetScene():
            self._resumePreview = bool(self.previewVRDisplayNode.GetVisibility())
            self.previewVRDisplayNode.SetVisibility(False)
        self._restoreOriginalRenderingVisibility()

    def onVolumeChanged(self, node):
        if node and node.GetAttribute("VolumeSculpt.Preview") == "1":
            self.volumeSelector.setCurrentNode(self.volumeNode)
            return
        if node is self.volumeNode:
            return
        self._endPreview()
        self.volumeNode = node
        self._updateButtons()

    def _sourceSignature(self):
        node = self.volumeNode
        image = node.GetImageData()
        if not image or not image.GetPointData().GetScalars():
            return None
        matrix = vtk.vtkMatrix4x4()
        node.GetIJKToRASMatrix(matrix)
        parent = node.GetParentTransformNode()
        return (image.GetExtent(), image.GetOrigin(), image.GetSpacing(),
                image.GetPointData().GetScalars().GetMTime(),
                tuple(matrix.GetElement(i, j) for i in range(4) for j in range(4)),
                node.GetTransformNodeID(), parent.GetTransformToWorldMTime() if parent else None)

    def _watchSource(self):
        self._stopWatchingSource()
        node = self.volumeNode
        self._previewSourceSignature = self._sourceSignature()
        for event in (vtk.vtkCommand.ModifiedEvent, node.ImageDataModifiedEvent, node.TransformModifiedEvent):
            self._sourceObservers.append((node, node.AddObserver(event, self._onSourceModified)))

    def _stopWatchingSource(self):
        for node, tag in self._sourceObservers:
            node.RemoveObserver(tag)
        self._sourceObservers.clear()
        self._previewSourceSignature = None

    def _onSourceModified(self, node, event):
        if node is not self.volumeNode or not self.previewNode:
            return
        if self._sourceSignature() != self._previewSourceSignature:
            self._endPreview()
            self.statusLabel.text = "Source data or geometry changed. Rebuild the preview before sculpting."

    def _endPreview(self):
        self._stopWatchingSource()
        self.deactivateLasso()
        self._restoreOriginalRenderingVisibility()
        self._removeExistingPreviewNode()
        self._resumePreview = False
        self.originalVRWasVisible = False
        self.hiddenValue = None
        self.mask = None
        self.maskShape = None
        self.undoStack = []
        self.redoStack = []
        self.originalVRDisplayNode = None
        self.renderBaselineScalarOpacity = []
        self.renderBaselineColor = []
        self.renderShift = 0.0
        self.renderOpacityScale = 1.0
        self.thresholdRenderingEnabled = False
        self.thresholdMinimum = 0.0
        self.thresholdMaximum = 0.0
        self.renderDataMinimum = 0.0
        self.renderDataMaximum = 0.0
        self._resetRenderingControlWidgets()
        self.statusLabel.text = "Initialize the preview to sculpt."
        self._updateButtons()

    def initializePreview(self):
        try:
            if not self.volumeNode or not self.volumeNode.GetImageData():
                raise RuntimeError("Please select a scalar volume first.")
            # Validate the same transform chain used for rasterization before
            # cloning a potentially large volume or hiding its rendering.
            self._worldToImageMatrix()
            source = slicer.util.arrayFromVolume(self.volumeNode)
            hidden = self._chooseHiddenValue(source)
            self._buildPreview(source, hidden)
        except Exception as exc:
            logging.exception("Volume Sculpt initialization failed")
            self.statusLabel.text = f"Initialization failed: {exc}"
            self._updateButtons()
            slicer.util.errorDisplay(str(exc), windowTitle="Volume Sculpt")

    def _buildPreview(self, source, hidden):
        # Stage a replacement without clearing the user's mask, history, or
        # display. These fields are replaced, never mutated in place below.
        fields = (
            "previewNode", "previewVRDisplayNode", "originalVRDisplayNode", "originalVRWasVisible",
            "mask", "maskShape", "hiddenValue", "renderBaselineScalarOpacity", "renderBaselineColor",
            "renderShift", "renderOpacityScale", "_unclampedOpacity", "thresholdRenderingEnabled", "thresholdMinimum",
            "thresholdMaximum", "renderDataMinimum", "renderDataMaximum", "renderDataIsInteger",
        )
        previous = {name: getattr(self, name) for name in fields}
        scene = slicer.mrmlScene
        vrLogic = slicer.modules.volumerendering.logic()
        existingIDs = {scene.GetNthNode(i).GetID() for i in range(scene.GetNumberOfNodes())}
        wasActive = self.lassoButton.checked
        sourceVR = vrLogic.GetFirstVolumeRenderingDisplayNode(self.volumeNode)
        sourceVisible = bool(sourceVR and sourceVR.GetVisibility())
        self.previewNode = self.previewVRDisplayNode = None
        try:
            if sourceVR is not self.originalVRDisplayNode:
                self.originalVRDisplayNode = sourceVR
                self.originalVRWasVisible = sourceVisible
            volumesLogic = slicer.modules.volumes.logic()
            previewName = scene.GenerateUniqueName(f"{self.volumeNode.GetName()} - VolumeSculpt Preview")
            try:
                self.previewNode = volumesLogic.CloneVolume(scene, self.volumeNode, previewName)
            except TypeError:
                self.previewNode = volumesLogic.CloneVolume(self.volumeNode, previewName)
            if not self.previewNode or self.previewNode.GetID() in existingIDs:
                raise RuntimeError("Could not create an independent preview.")
            self.previewNode.SetAttribute("VolumeSculpt.Preview", "1")
            if np.issubdtype(source.dtype, np.integer) and hidden < np.iinfo(source.dtype).min:
                cast = vtk.vtkImageCast()
                cast.SetInputData(self.previewNode.GetImageData())
                cast.SetOutputScalarType(vtk.VTK_SHORT if source.dtype.itemsize == 1 else vtk.VTK_INT)
                cast.Update()
                self.previewNode.SetAndObserveImageData(cast.GetOutput())
            self.previewVRDisplayNode = vrLogic.CreateDefaultVolumeRenderingNodes(self.previewNode)
            if not self.previewVRDisplayNode:
                self.previewVRDisplayNode = vrLogic.GetFirstVolumeRenderingDisplayNode(self.previewNode)
            if not self.previewVRDisplayNode or self.previewVRDisplayNode.GetID() in existingIDs:
                raise RuntimeError("Could not create an independent preview display.")

            sourceProperty = sourceVR.GetVolumePropertyNode() if sourceVR else None
            previewProperty = self.previewVRDisplayNode.GetVolumePropertyNode()
            if not previewProperty or previewProperty.GetID() in existingIDs:
                raise RuntimeError("Could not create an independent preview property.")
            if sourceProperty:
                previewProperty.Copy(sourceProperty)

            self.maskShape = tuple(source.shape)
            self.mask = np.ones(self.maskShape, dtype=bool)
            self.hiddenValue = hidden
            self.thresholdRenderingEnabled = False
            self._captureRenderingBaseline()
            self._applyRenderingAdjustment()
            self._refreshPreview()
            if not wasActive:
                # Call directly so observer setup exceptions reach this rollback.
                self.activateLasso()
            owned = self._previewNodesCreatedSince(existingIDs)
            if sourceVR:
                sourceVR.SetVisibility(False)
            self._configurePreviewControls(source)
        except Exception:
            if not wasActive:
                self.deactivateLasso()
            if self.previewNode and not self.previewVRDisplayNode:
                self.previewVRDisplayNode = vrLogic.GetFirstVolumeRenderingDisplayNode(self.previewNode)
            failed = self._previewNodesCreatedSince(existingIDs)
            for name, value in previous.items():
                setattr(self, name, value)
            self._removeOwnedNodes(failed)
            if sourceVR and sourceVR.GetScene():
                sourceVR.SetVisibility(sourceVisible)
            if not self.previewNode:
                self._resetRenderingControlWidgets()
            raise

        oldNodes, self._ownedPreviewNodes = self._ownedPreviewNodes, owned
        self._watchSource()
        self._removeOwnedNodes(oldNodes)
        self.undoStack = []
        self.redoStack = []
        self._resumePreview = False
        self.lassoButton.blockSignals(True)
        self.lassoButton.checked = True
        self.lassoButton.blockSignals(False)
        self.statusLabel.text = "Preview ready"
        self._updateButtons()

    def _configurePreviewControls(self, source):
        # A rebuild may fail partway through setting slider ranges or values.
        # Restore the widgets without re-applying changes to either volume.
        sliderFields = ("decimals", "minimum", "maximum", "singleStep", "value", "enabled")
        controls = [
            (self.shiftSlider, sliderFields),
            (self.renderOpacitySlider, sliderFields),
            (self.thresholdMinSlider, sliderFields),
            (self.thresholdMaxSlider, sliderFields),
            (self.thresholdRenderingCheckBox, ("checked", "enabled")),
        ]
        saved = [(widget, {key: getattr(widget, key) for key in keys}) for widget, keys in controls]
        try:
            self._configureRenderingAdjustmentControls(source)
        except Exception:
            for widget, values in saved:
                widget.blockSignals(True)
                try:
                    for key, value in values.items():
                        setattr(widget, key, value)
                finally:
                    widget.blockSignals(False)
            raise

    def _piecewiseFunctionNodes(self, function):
        nodes = []
        if not function:
            return nodes
        for index in range(function.GetSize()):
            value = [0.0, 0.0, 0.5, 0.0]
            function.GetNodeValue(index, value)
            nodes.append(tuple(float(v) for v in value))
        return nodes

    def _colorTransferFunctionNodes(self, function):
        nodes = []
        if not function:
            return nodes
        for index in range(function.GetSize()):
            value = [0.0, 0.0, 0.0, 0.0, 0.5, 0.0]
            function.GetNodeValue(index, value)
            nodes.append(tuple(float(v) for v in value))
        return nodes

    def _captureRenderingBaseline(self):
        self.renderBaselineScalarOpacity = []
        self.renderBaselineColor = []
        self.renderShift = 0.0
        self.renderOpacityScale = 1.0
        if not self.previewVRDisplayNode or not self.previewVRDisplayNode.GetVolumePropertyNode():
            return
        volumeProperty = self.previewVRDisplayNode.GetVolumePropertyNode().GetVolumeProperty()
        self.renderBaselineScalarOpacity = self._piecewiseFunctionNodes(volumeProperty.GetScalarOpacity())
        self.renderBaselineColor = self._colorTransferFunctionNodes(volumeProperty.GetRGBTransferFunction())

    def _safeShiftRangeForNodes(self, nodes):
        # All inner points move by the same amount while first/last remain fixed.
        # Limit the slider so point ordering cannot be inverted.
        if len(nodes) < 3:
            return None
        firstX = float(nodes[0][0])
        secondX = float(nodes[1][0])
        penultimateX = float(nodes[-2][0])
        lastX = float(nodes[-1][0])
        span = max(abs(lastX - firstX), 1.0)
        epsilon = max(span * 1e-6, 1e-3)
        return (firstX - secondX + epsilon, lastX - penultimateX - epsilon)

    def _configureRenderingAdjustmentControls(self, sourceArray):
        ranges = []
        for nodes in (self.renderBaselineScalarOpacity, self.renderBaselineColor):
            r = self._safeShiftRangeForNodes(nodes)
            if r:
                ranges.append(r)
        if ranges:
            minimum = max(r[0] for r in ranges)
            maximum = min(r[1] for r in ranges)
        else:
            dataMin = float(np.min(sourceArray))
            dataMax = float(np.max(sourceArray))
            span = max(dataMax - dataMin, 1.0)
            minimum, maximum = -0.5 * span, 0.5 * span
        if maximum <= minimum:
            minimum, maximum = -1.0, 1.0
        # Keep the widget practical even when a preset has very distant guard points.
        dataMin = float(np.min(sourceArray))
        dataMax = float(np.max(sourceArray))
        dataSpan = max(dataMax - dataMin, 1.0)
        practical = max(dataSpan, 100.0)
        minimum = max(minimum, -practical)
        maximum = min(maximum, practical)
        if maximum <= minimum:
            minimum, maximum = -0.5 * practical, 0.5 * practical

        step = max((maximum - minimum) / 1000.0, 0.1)
        # CT typically benefits from whole-HU increments, while float MR data may need fractions.
        if np.issubdtype(sourceArray.dtype, np.integer):
            step = max(1.0, round(step))

        self.renderDataMinimum = float(np.min(sourceArray))
        self.renderDataMaximum = float(np.max(sourceArray))
        self.renderDataIsInteger = bool(np.issubdtype(sourceArray.dtype, np.integer))

        self.shiftSlider.blockSignals(True)
        self.renderOpacitySlider.blockSignals(True)
        self.shiftSlider.minimum = float(minimum)
        self.shiftSlider.maximum = float(maximum)
        self.shiftSlider.singleStep = float(step)
        self.shiftSlider.decimals = 0 if np.issubdtype(sourceArray.dtype, np.integer) else 2
        self.shiftSlider.value = 0.0
        self.renderOpacitySlider.maximum = 2.0
        self._unclampedOpacity = None
        self.renderOpacitySlider.value = 1.0
        self.shiftSlider.enabled = True
        self.renderOpacitySlider.enabled = True
        self.shiftSlider.blockSignals(False)
        self.renderOpacitySlider.blockSignals(False)
        # Configure density-threshold controls over the actual source data range.
        thresholdStep = 1.0 if self.renderDataIsInteger else max(
            (self.renderDataMaximum - self.renderDataMinimum) / 2000.0, 0.001
        )
        thresholdDecimals = 0 if self.renderDataIsInteger else 2
        defaultLow, defaultHigh = self._defaultThresholdRange()
        for widget in (self.thresholdMinSlider, self.thresholdMaxSlider):
            widget.blockSignals(True)
            widget.minimum = float(self.renderDataMinimum)
            widget.maximum = float(self.renderDataMaximum)
            widget.singleStep = float(thresholdStep)
            widget.decimals = thresholdDecimals
        self.thresholdMinSlider.value = float(defaultLow)
        self.thresholdMaxSlider.value = float(defaultHigh)
        self.thresholdMinimum = float(defaultLow)
        self.thresholdMaximum = float(defaultHigh)
        self.thresholdRenderingEnabled = False
        self.thresholdRenderingCheckBox.blockSignals(True)
        self.thresholdRenderingCheckBox.checked = False
        self.thresholdRenderingCheckBox.enabled = True
        self.thresholdRenderingCheckBox.blockSignals(False)
        self.thresholdMinSlider.enabled = False
        self.thresholdMaxSlider.enabled = False
        self.thresholdMinSlider.blockSignals(False)
        self.thresholdMaxSlider.blockSignals(False)
        self.resetRenderingButton.enabled = True

    def _resetRenderingControlWidgets(self):
        if not hasattr(self, "shiftSlider"):
            return
        self.shiftSlider.blockSignals(True)
        self.renderOpacitySlider.blockSignals(True)
        self.shiftSlider.value = 0.0
        self.renderOpacitySlider.maximum = 2.0
        self._unclampedOpacity = None
        self.renderOpacitySlider.value = 1.0
        self.shiftSlider.enabled = False
        self.renderOpacitySlider.enabled = False
        self.shiftSlider.blockSignals(False)
        self.renderOpacitySlider.blockSignals(False)
        if hasattr(self, "thresholdRenderingCheckBox"):
            self.thresholdRenderingCheckBox.blockSignals(True)
            self.thresholdRenderingCheckBox.checked = False
            self.thresholdRenderingCheckBox.enabled = False
            self.thresholdRenderingCheckBox.blockSignals(False)
            self.thresholdMinSlider.enabled = False
            self.thresholdMaxSlider.enabled = False
        self.resetRenderingButton.enabled = False

    def _formatThresholdValue(self, value):
        return f"{float(value):.0f}" if self.renderDataIsInteger else f"{float(value):.2f}"

    def _defaultThresholdRange(self):
        """Choose a useful starting range without assuming a universal CTA threshold.

        We use the region where the copied baseline scalar-opacity function is visibly non-zero.
        If that cannot be inferred, use the full source range. The threshold starts OFF, so this
        never changes the initialized rendering until the user explicitly enables it.
        """
        lo = float(self.renderDataMinimum)
        hi = float(self.renderDataMaximum)
        positiveX = [
            float(node[0]) for node in self.renderBaselineScalarOpacity
            if float(node[1]) > 0.01 and lo <= float(node[0]) <= hi
        ]
        if positiveX:
            lo = min(positiveX)
            hi = max(positiveX)
        if hi < lo:
            lo, hi = hi, lo
        return lo, hi

    def onThresholdRenderingToggled(self, checked):
        if not self.previewVRDisplayNode:
            return
        self.thresholdRenderingEnabled = bool(checked)
        slider = self.renderOpacitySlider
        if checked:
            self._unclampedOpacity = slider.value if slider.value > 1.0 else None
        slider.blockSignals(True)
        try:
            slider.maximum = 1.0 if checked else 2.0
            if not checked and self._unclampedOpacity is not None:
                slider.value = self._unclampedOpacity
                self._unclampedOpacity = None
            self.renderOpacityScale = float(slider.value)
        finally:
            slider.blockSignals(False)
        self.thresholdMinSlider.enabled = bool(checked)
        self.thresholdMaxSlider.enabled = bool(checked)
        # Shift manipulates the baseline transfer function. In threshold mode the displayed
        # density limits must remain numerically exact, so Shift is intentionally disabled.
        self.shiftSlider.enabled = not bool(checked)
        if checked and abs(float(self.shiftSlider.value)) > 1e-12:
            self.shiftSlider.blockSignals(True)
            self.shiftSlider.value = 0.0
            self.shiftSlider.blockSignals(False)
            self.renderShift = 0.0
        self._applyRenderingAdjustment()
        self._updateExportSummary()

    def onThresholdMinimumChanged(self, value):
        if not self.previewVRDisplayNode:
            return
        minimum = float(value)
        maximum = float(self.thresholdMaxSlider.value)
        if minimum > maximum:
            self.thresholdMaxSlider.blockSignals(True)
            self.thresholdMaxSlider.value = minimum
            self.thresholdMaxSlider.blockSignals(False)
            maximum = minimum
        self.thresholdMinimum = minimum
        self.thresholdMaximum = maximum
        if self.thresholdRenderingEnabled:
            self._applyRenderingAdjustment()
        self._updateExportSummary()

    def onThresholdMaximumChanged(self, value):
        if not self.previewVRDisplayNode:
            return
        maximum = float(value)
        minimum = float(self.thresholdMinSlider.value)
        if maximum < minimum:
            self.thresholdMinSlider.blockSignals(True)
            self.thresholdMinSlider.value = maximum
            self.thresholdMinSlider.blockSignals(False)
            minimum = maximum
        self.thresholdMinimum = minimum
        self.thresholdMaximum = maximum
        if self.thresholdRenderingEnabled:
            self._applyRenderingAdjustment()
        self._updateExportSummary()

    def _updateExportSummary(self, _value=None):
        ready = self.previewNode is not None and self.mask is not None
        density = ready and self.thresholdRenderingEnabled
        filtered = self.useOpacityCheckBox.checked
        self.opacityThresholdSpin.enabled = ready and filtered and not density
        self.useOpacityCheckBox.text = "Filter by density range" if density else "Filter by scalar opacity"

        # The rendering range can be active even when export uses the entire mask.
        title = "Advanced"
        if density:
            low = self._formatThresholdValue(self.thresholdMinimum)
            high = self._formatThresholdValue(self.thresholdMaximum)
            units = self.volumeNode.GetVoxelValueUnits()
            hu = units and units.GetCodeValue() in ("[hnsf'U]", "HU")
            interval = f"{low}–{high}" + (" HU" if hu else "")
            title += f"   ·   {interval}"
        elif ready and self.renderShift:
            title += f"   ·   Shift {self.renderShift:+g}"
        self.advancedBox.text = title

        rule = "Mask only"
        if filtered and ready:
            condition = interval if density else f"opacity ≥ {self.opacityThresholdSpin.value:.3f}"
            rule = f"Mask ∩ {condition}"
        self.exportSummary.text = f"Export: {rule}" if ready else ""
        self.exportSummary.visible = ready

    def onRenderingAdjustmentChanged(self, value=None):
        if not self.previewVRDisplayNode or not self.renderBaselineScalarOpacity:
            return
        # A user adjustment in threshold mode supersedes the saved scale.
        if self.thresholdRenderingEnabled:
            self._unclampedOpacity = None
        self.renderShift = float(self.shiftSlider.value)
        self.renderOpacityScale = float(self.renderOpacitySlider.value)
        try:
            self._applyRenderingAdjustment()
            self._updateExportSummary()
        except Exception as exc:
            logging.exception("Live rendering adjustment failed")
            self.statusLabel.text = f"Rendering adjustment failed: {exc}"

    def resetRenderingAdjustment(self):
        if not self.previewVRDisplayNode:
            return
        self.shiftSlider.blockSignals(True)
        self.renderOpacitySlider.blockSignals(True)
        self.shiftSlider.value = 0.0
        self.renderOpacitySlider.maximum = 2.0
        self._unclampedOpacity = None
        self.renderOpacitySlider.value = 1.0
        self.shiftSlider.blockSignals(False)
        self.renderOpacitySlider.blockSignals(False)
        self.thresholdRenderingCheckBox.blockSignals(True)
        self.thresholdRenderingCheckBox.checked = False
        self.thresholdRenderingCheckBox.blockSignals(False)
        self.thresholdRenderingEnabled = False
        self.thresholdMinSlider.enabled = False
        self.thresholdMaxSlider.enabled = False
        self.shiftSlider.enabled = True
        defaultLow, defaultHigh = self._defaultThresholdRange()
        self.thresholdMinSlider.blockSignals(True)
        self.thresholdMaxSlider.blockSignals(True)
        self.thresholdMinSlider.value = float(defaultLow)
        self.thresholdMaxSlider.value = float(defaultHigh)
        self.thresholdMinSlider.blockSignals(False)
        self.thresholdMaxSlider.blockSignals(False)
        self.thresholdMinimum = float(defaultLow)
        self.thresholdMaximum = float(defaultHigh)
        self.renderShift = 0.0
        self.renderOpacityScale = 1.0
        self._applyRenderingAdjustment()
        self._updateExportSummary()
        self.statusLabel.text = "Rendering reset"

    def _applyRenderingAdjustment(self):
        if not self.previewVRDisplayNode or not self.previewVRDisplayNode.GetVolumePropertyNode():
            return
        propertyNode = self.previewVRDisplayNode.GetVolumePropertyNode()
        volumeProperty = propertyNode.GetVolumeProperty()
        scalarOpacity = volumeProperty.GetScalarOpacity()
        colorFunction = volumeProperty.GetRGBTransferFunction()
        shift = float(self.renderShift)
        opacityScale = float(self.renderOpacityScale)

        wasModifying = propertyNode.StartModify()
        try:
            scalarOpacity.RemoveAllPoints()
            if self.thresholdRenderingEnabled:
                low = min(float(self.thresholdMinimum), float(self.thresholdMaximum))
                high = max(float(self.thresholdMinimum), float(self.thresholdMaximum))
                visibleOpacity = min(max(opacityScale, 0.0), 1.0)
                # A half scalar-unit edge gives an exact integer threshold for CT while
                # retaining a sharp but stable interpolation boundary in VTK. For float
                # volumes use a tiny fraction of the data span.
                if self.renderDataIsInteger:
                    edge = 0.5
                else:
                    edge = max((self.renderDataMaximum - self.renderDataMinimum) * 1e-6, 1e-6)
                points = []
                if low > self.renderDataMinimum:
                    points.append((self.renderDataMinimum, 0.0))
                    points.append((max(self.renderDataMinimum, low - edge), 0.0))
                points.append((low, visibleOpacity))
                if high > low:
                    points.append((high, visibleOpacity))
                if high < self.renderDataMaximum:
                    points.append((min(self.renderDataMaximum, high + edge), 0.0))
                    points.append((self.renderDataMaximum, 0.0))
                # Avoid duplicate X values while preserving the visible value at exact
                # lower/upper source boundaries. This matters when the user thresholds
                # all the way to the acquired data minimum or maximum.
                collapsed = {}
                for x, y in points:
                    x = float(x)
                    y = float(y)
                    if x in collapsed:
                        collapsed[x] = max(collapsed[x], y)
                    else:
                        collapsed[x] = y
                for x in sorted(collapsed):
                    scalarOpacity.AddPoint(float(x), float(collapsed[x]))
            else:
                n = len(self.renderBaselineScalarOpacity)
                for index, (x, opacity, midpoint, sharpness) in enumerate(self.renderBaselineScalarOpacity):
                    movedX = x + shift if 0 < index < n - 1 else x
                    movedOpacity = min(max(opacity * opacityScale, 0.0), 1.0)
                    scalarOpacity.AddPoint(float(movedX), float(movedOpacity), float(midpoint), float(sharpness))

            if self.renderBaselineColor:
                colorFunction.RemoveAllPoints()
                n = len(self.renderBaselineColor)
                for index, (x, r, g, b, midpoint, sharpness) in enumerate(self.renderBaselineColor):
                    movedX = x + shift if 0 < index < n - 1 else x
                    colorFunction.AddRGBPoint(
                        float(movedX), float(r), float(g), float(b), float(midpoint), float(sharpness)
                    )
            # Keep masked-out voxels invisible regardless of the display shift/opacity.
            self._forceHiddenValueTransparent()
        finally:
            propertyNode.EndModify(wasModifying)
        propertyNode.Modified()
        self.previewVRDisplayNode.Modified()

    def _chooseHiddenValue(self, array):
        dtype = array.dtype
        dataMin = array.min().item()
        dataMax = array.max().item()
        if np.issubdtype(dtype, np.integer):
            # Keep the GPU transfer table close to the acquired range. INT_MIN
            # can spread a few thousand CT values over billions of units.
            info = np.iinfo(dtype)
            if dataMin > info.min:
                return dataMin - 1
            if dataMax < info.max:
                return dataMax + 1
            if dtype.itemsize <= 2:
                # Reserve one value in a wider signed preview. Do not change the
                # source or the numeric units used for thresholding and export.
                return dataMin - 1
            raise RuntimeError("The source volume uses the full integer range; no safe hidden sentinel value is available.")
        if np.issubdtype(dtype, np.floating):
            if not math.isfinite(dataMin) or not math.isfinite(dataMax):
                raise RuntimeError("The source volume contains non-finite values.")
            with np.errstate(over="ignore"):
                value = dtype.type(dataMin - max(dataMax - dataMin, 1.0) - 1.0).item()
            if not math.isfinite(value) or value >= dataMin:
                raise RuntimeError("No finite, distinct hidden value is available for the preview.")
            return value
        raise RuntimeError(f"Unsupported scalar type: {dtype}")

    def _forceHiddenValueTransparent(self):
        if not self.previewVRDisplayNode:
            return
        propertyNode = self.previewVRDisplayNode.GetVolumePropertyNode()
        if not propertyNode:
            return
        volumeProperty = propertyNode.GetVolumeProperty()
        opacity = volumeProperty.GetScalarOpacity()
        try:
            opacity.RemovePoint(float(self.hiddenValue))
        except Exception:
            pass
        opacity.AddPoint(float(self.hiddenValue), 0.0)
        propertyNode.Modified()

    def _previewNodesCreatedSince(self, existingIDs):
        # Only take ownership of the clone and its newly created dependencies.
        # References can later be changed or shared by other modules.
        nodes = []
        if self.previewNode:
            nodes.append(self.previewNode)
            nodes.extend(self.previewNode.GetNthDisplayNode(i)
                         for i in range(self.previewNode.GetNumberOfDisplayNodes()))
        if self.previewVRDisplayNode:
            if self.previewVRDisplayNode not in nodes:
                nodes.append(self.previewVRDisplayNode)
            nodes.extend([self.previewVRDisplayNode.GetVolumePropertyNode(), self.previewVRDisplayNode.GetROINode()])
        return [n for n in nodes if n and n.GetID() not in existingIDs]

    def _removeExistingPreviewNode(self):
        # Drop references before RemoveNode sends synchronous scene notifications.
        owned, self._ownedPreviewNodes = self._ownedPreviewNodes, []
        self.previewNode = None
        self.previewVRDisplayNode = None
        self._removeOwnedNodes(owned)

    @staticmethod
    def _removeOwnedNodes(nodes):
        scene = slicer.mrmlScene
        if scene.IsClosing():
            return
        for node in nodes:
            if node.GetScene() != scene:
                continue
            # A display/property shared with another volume belongs to the user now.
            # CloneVolume can leave stale scene index entries. Inspect actual
            # node reference roles, including references added after cloning.
            if any(scene.GetNthNode(i).HasNodeReferenceID(None, node.GetID())
                   for i in range(scene.GetNumberOfNodes())):
                continue
            scene.RemoveNode(node)

    def _restoreOriginalRenderingVisibility(self):
        if self.originalVRDisplayNode and self.originalVRDisplayNode.GetScene():
            self.originalVRDisplayNode.SetVisibility(self.originalVRWasVisible)

    def onLassoToggled(self, checked):
        if checked:
            if self.mask is None or not self.previewNode:
                self.lassoButton.blockSignals(True)
                self.lassoButton.checked = False
                self.lassoButton.blockSignals(False)
                slicer.util.errorDisplay("Initialize the preview first.", windowTitle="Volume Sculpt")
                return
            try:
                self.activateLasso()
            except Exception as exc:
                logging.exception("Volume Sculpt could not activate persistent sculpt mode")
                self.deactivateLasso()
                self.statusLabel.text = f"Could not activate sculpt mode: {exc}"
                slicer.util.errorDisplay(str(exc), windowTitle="Volume Sculpt")
        else:
            self.deactivateLasso()
            self.statusLabel.text = "Sculpt mode off"

    def activateLasso(self):
        """Enable persistent sculpt mode in the first 3D view.

        V1.0.6 deliberately does not remap Slicer's camera mouse gestures.
        Normal left-drag therefore keeps its native rotate behavior. A lasso starts
        only when the user is holding the S key at the moment of left-button press.
        Once a sculpt drag has started, only that drag's press/move/release events
        are aborted so the camera cannot move underneath the lasso.
        """
        self.deactivateLasso(updateButton=False)
        threeDView = self._firstVisible3DView()
        if not threeDView:
            raise RuntimeError("No 3D view is available.")
        self.threeDView = threeDView
        self.qtOverlayFailed = False
        self.interactorStyle = None
        try:
            self.interactorStyle = threeDView.interactorObserver()
        except Exception:
            pass
        self.interactor = threeDView.renderWindow().GetInteractor()
        if not self.interactor:
            raise RuntimeError("Could not access the 3D render-window interactor.")

        renderers = threeDView.renderWindow().GetRenderers()
        self.activeRenderer = renderers.GetFirstRenderer()
        if not self.activeRenderer:
            raise RuntimeError("Could not access the 3D renderer.")

        # Do not touch vtkMRMLCameraWidget mappings in this version. This avoids
        # version-dependent camera-displayable-manager APIs and preserves every
        # stock Slicer 3D navigation gesture.
        self.cameraWidget = None
        self.cameraMappingsChanged = False
        self.sculptKeyDown = False

        self.observerTags = []
        self.observerCallbacks = []
        self._addAbortableObserver(vtk.vtkCommand.KeyPressEvent, self._onKeyPress)
        self._addAbortableObserver(vtk.vtkCommand.KeyReleaseEvent, self._onKeyRelease)
        self._addAbortableObserver(vtk.vtkCommand.LeftButtonPressEvent, self._onLeftPress)
        self._addAbortableObserver(vtk.vtkCommand.MouseMoveEvent, self._onMouseMove)
        self._addAbortableObserver(vtk.vtkCommand.LeftButtonReleaseEvent, self._onLeftRelease)

        self.statusLabel.text = "Sculpt mode on"
        self.lassoButton.text = "Sculpt mode ON"
        self.shortcutLabel.enabled = True

    def _addAbortableObserver(self, eventId, handler):
        """Observe an interactor event and optionally abort lower-priority handlers.

        The handler returns True when the current event belongs exclusively to
        Volume Sculpt. We then set the abort flag on the Python observer command.
        This is the key fix that prevents Slicer's camera from also processing the
        left-button drag.
        """
        holder = {}

        def callback(caller, eventName):
            shouldAbort = False
            try:
                shouldAbort = bool(handler(caller, eventName))
            except Exception:
                logging.exception("Volume Sculpt interaction callback failed")
                # Left sculpt events should fail closed: do not let a partial lasso
                # unexpectedly rotate the camera after an exception.
                shouldAbort = eventId in (
                    vtk.vtkCommand.LeftButtonPressEvent,
                    vtk.vtkCommand.LeftButtonReleaseEvent,
                ) or self.drawing
            try:
                command = caller.GetCommand(holder["tag"])
                command.AbortFlagOff()
                if shouldAbort:
                    command.AbortFlagOn()
            except Exception:
                logging.exception("Volume Sculpt could not set VTK event abort flag")

        tag = self.interactor.AddObserver(eventId, callback, 100.0)
        holder["tag"] = tag
        self.observerTags.append((eventId, tag))
        self.observerCallbacks.append(callback)

    def _restoreCameraInteraction(self):
        # V1.0.6 never changes Slicer's camera mappings, so there is nothing to restore.
        self.cameraMappingsChanged = False
        self.cameraWidget = None

    def deactivateLasso(self, updateButton=True):
        if self.interactor:
            for _, tag in self.observerTags:
                try:
                    self.interactor.RemoveObserver(tag)
                except Exception:
                    pass
        self.observerTags = []
        self.observerCallbacks = []

        self._restoreCameraInteraction()
        # Restore the interactor's normal update-rate hint before releasing it.
        try:
            if self.originalDesiredUpdateRate is not None and self.interactor:
                self.interactor.SetDesiredUpdateRate(float(self.originalDesiredUpdateRate))
        except Exception:
            pass
        self.originalDesiredUpdateRate = None
        self._removeOverlay()
        self.interactor = None
        self.interactorStyle = None
        self.activeRenderer = None
        self.threeDView = None
        self.qtOverlayFailed = False
        self.drawing = False
        self.sculptKeyDown = False
        self.lassoPoints = []
        self.lassoCurrentPoint = None
        if hasattr(self, "lassoButton"):
            self.lassoButton.text = "Sculpt mode OFF"
            self.shortcutLabel.enabled = False
            if updateButton and self.lassoButton.checked:
                self.lassoButton.blockSignals(True)
                self.lassoButton.checked = False
                self.lassoButton.blockSignals(False)

    def _onKeyPress(self, caller, event):
        try:
            key = (self.interactor.GetKeySym() or "").lower()
            if key == self.sculptKey:
                self.sculptKeyDown = True
                # Reflowing the dock label between key-down and mouse-up can
                # resize the 3D viewport and invalidate a valid lasso.
                slicer.util.showStatusMessage("S held — left-drag now sculpts. Release S for normal camera rotation.", 1500)
        except Exception:
            logging.exception("Volume Sculpt key-press handling failed")
        # Do not abort the key itself; only the S+left mouse drag belongs exclusively
        # to Volume Sculpt. This keeps the rest of Slicer's keyboard handling intact.
        return False

    def _onKeyRelease(self, caller, event):
        try:
            key = (self.interactor.GetKeySym() or "").lower()
            if key == self.sculptKey:
                self.sculptKeyDown = False
                if not self.drawing:
                    slicer.util.showStatusMessage(
                        "Sculpt mode ACTIVE — hold S + left-drag to sculpt; normal left-drag rotates.", 1500
                    )
        except Exception:
            logging.exception("Volume Sculpt key-release handling failed")
        return False

    def _viewDimensions(self):
        # Stored VTK coordinates cannot be mixed across viewport or DPI changes.
        return (self._qtWidgetDimension("width"), self._qtWidgetDimension("height"),
                *self.threeDView.renderWindow().GetSize())

    def _strokeViewChanged(self):
        if self._strokeDimensions == self._viewDimensions():
            return False
        if self._strokeDimensions is not None:
            self._strokeDimensions = None
            self._removeOverlay()
            self.statusLabel.text = "3D view size changed. Draw the lasso again."
        return True

    def _onLeftPress(self, caller, event):
        # Crucial behavior: an ordinary left press is not ours at all. It passes
        # straight through to Slicer's native camera widget and rotates normally.
        if not self.sculptKeyDown:
            return False
        try:
            # Showing the overlay can finish a pending Qt dock layout. Keep
            # the press at the same screen location across that initial reflow.
            x, y = self.interactor.GetEventPosition()
            width, height, rw, rh = self._viewDimensions()
            origin = self.threeDView.mapToGlobal(qt.QPoint(0, 0))
            self._clearQtOverlayPixmaps()
            self._strokeDimensions = self._viewDimensions()
            newWidth, newHeight, newRW, newRH = self._strokeDimensions
            if self._strokeDimensions != (width, height, rw, rh) and min(width, height, rw, rh, newWidth, newHeight) > 0:
                offset = origin - self.threeDView.mapToGlobal(qt.QPoint(0, 0))
                x = round((x * width / rw + offset.x()) * newRW / newWidth)
                y = newRH - 1 - round(((rh - 1 - y) * height / rh + offset.y()) * newRH / newHeight)
            self.drawing = True
            startPoint = (x, y)
            self.lassoPoints = [startPoint]
            self.lassoCurrentPoint = startPoint
            self.overlayLastRenderTime = 0.0
            self.qtLastPathPoint = startPoint
            # The normal path uses a transparent Qt overlay and therefore does not
            # touch the 3D render-window update rate. If Qt overlay setup fails, the
            # VTK fallback below will still use the legacy interactive-rate hint.
            self.originalDesiredUpdateRate = None
            self._updateOverlay(forceRender=True)
        except Exception:
            logging.exception("Volume Sculpt lasso press failed")
        return True

    def _onMouseMove(self, caller, event):
        # After an S+left drag starts, keep owning the drag until left release even
        # if S is released halfway through. This prevents the camera from suddenly
        # rotating in the middle of a contour.
        if not self.drawing:
            return False
        try:
            if self._strokeViewChanged():
                return True  # retain the mouse grab until the corresponding release
            p = tuple(self.interactor.GetEventPosition())
            # Always move the visual endpoint to the actual cursor. This makes the
            # line feel attached to the mouse even when we do not store every event.
            self.lassoCurrentPoint = p
            if (not self.lassoPoints or
                    math.hypot(p[0] - self.lassoPoints[-1][0], p[1] - self.lassoPoints[-1][1]) >= self.traceMinDistancePx):
                self.lassoPoints.append(p)
            # V1.0.10 updates a transparent Qt overlay only. This avoids re-rendering
            # the potentially expensive thresholded CTA volume on every MouseMove.
            self._updateOverlay(forceRender=False)
        except Exception:
            logging.exception("Volume Sculpt lasso move failed")
        return True

    def _onLeftRelease(self, caller, event):
        if not self.drawing:
            # Ordinary left-button release belongs to Slicer camera interaction.
            return False
        self.drawing = False
        try:
            if self._strokeViewChanged():
                return True
            p = tuple(self.interactor.GetEventPosition())
            self.lassoCurrentPoint = p
            if not self.lassoPoints or p != self.lassoPoints[-1]:
                self.lassoPoints.append(p)
            self._updateOverlay(forceRender=True)
            points = simplify_polyline(self.lassoPoints)
            if len(points) < 3:
                raise RuntimeError("Lasso is too small. Draw a larger closed contour.")
            self._applyLasso(points)
        except Exception as exc:
            logging.exception("Volume Sculpt lasso application failed")
            slicer.util.errorDisplay(str(exc), windowTitle="Volume Sculpt")
            self.statusLabel.text = f"Lasso failed: {exc}"
        finally:
            try:
                if self.originalDesiredUpdateRate is not None and self.interactor:
                    self.interactor.SetDesiredUpdateRate(float(self.originalDesiredUpdateRate))
            except Exception:
                pass
            self.originalDesiredUpdateRate = None
            self.lassoPoints = []
            self.lassoCurrentPoint = None
            self._removeOverlay()
        return True

    def _qtWidgetDimension(self, name):
        if not self.threeDView:
            return 0
        value = getattr(self.threeDView, name, 0)
        try:
            if callable(value):
                value = value()
        except Exception:
            pass
        try:
            return max(int(value), 0)
        except Exception:
            return 0

    def _ensureQtOverlay(self):
        """Create/resize two transparent QLabel overlays above the 3D view.

        The traced path is persistent and updated incrementally. The current-to-start
        closure line has its own tiny transparent pixmap and is redrawn every mouse
        event. Crucially, neither operation calls vtkRenderWindow.Render().
        """
        if self.qtOverlayFailed or not self.threeDView:
            return False
        try:
            width = self._qtWidgetDimension("width")
            height = self._qtWidgetDimension("height")
            if width < 2 or height < 2:
                return False
            rwSize = self.threeDView.renderWindow().GetSize()
            renderWidth = max(int(rwSize[0]), 1)
            renderHeight = max(int(rwSize[1]), 1)
            needsResize = (
                not self.qtPathLabel
                or width != self.qtOverlayWidgetWidth
                or height != self.qtOverlayWidgetHeight
                or renderWidth != self.qtOverlayRenderWidth
                or renderHeight != self.qtOverlayRenderHeight
            )
            if not self.qtPathLabel:
                self.qtPathLabel = qt.QLabel(self.threeDView)
                self.qtClosureLabel = qt.QLabel(self.threeDView)
                for label in (self.qtPathLabel, self.qtClosureLabel):
                    label.setAttribute(qt.Qt.WA_TransparentForMouseEvents, True)
                    try:
                        label.setAttribute(qt.Qt.WA_TranslucentBackground, True)
                    except Exception:
                        pass
                    label.styleSheet = "background: transparent; border: none;"
                    label.show()
                    try:
                        label.raise_()
                    except Exception:
                        pass
                needsResize = True
            if needsResize:
                self.qtOverlayWidgetWidth = width
                self.qtOverlayWidgetHeight = height
                self.qtOverlayRenderWidth = renderWidth
                self.qtOverlayRenderHeight = renderHeight
                for label in (self.qtPathLabel, self.qtClosureLabel):
                    label.setGeometry(0, 0, width, height)
                self.qtPathPixmap = qt.QPixmap(width, height)
                self.qtClosurePixmap = qt.QPixmap(width, height)
                self.qtPathPixmap.fill(qt.Qt.transparent)
                self.qtClosurePixmap.fill(qt.Qt.transparent)
                self.qtPathLabel.setPixmap(self.qtPathPixmap)
                self.qtClosureLabel.setPixmap(self.qtClosurePixmap)
                self.qtLastPathPoint = None
                self.qtPathDrawnCount = 0
            for label in (self.qtPathLabel, self.qtClosureLabel):
                label.show()
                try:
                    label.raise_()
                except Exception:
                    pass
            return True
        except Exception:
            logging.exception("Volume Sculpt Qt overlay unavailable; falling back to VTK overlay")
            self.qtOverlayFailed = True
            self._destroyQtOverlay()
            return False

    def _vtkToQtPoint(self, point):
        x, y = point
        width = max(self.qtOverlayWidgetWidth, 1)
        height = max(self.qtOverlayWidgetHeight, 1)
        rw = max(self.qtOverlayRenderWidth, 1)
        rh = max(self.qtOverlayRenderHeight, 1)
        qx = float(x) * float(width) / float(rw)
        qy = float(rh - 1 - y) * float(height) / float(rh)
        return qt.QPointF(qx, qy)

    def _clearQtOverlayPixmaps(self):
        if not self._ensureQtOverlay():
            return False
        try:
            self.qtPathPixmap.fill(qt.Qt.transparent)
            self.qtClosurePixmap.fill(qt.Qt.transparent)
            self.qtPathLabel.setPixmap(self.qtPathPixmap)
            self.qtClosureLabel.setPixmap(self.qtClosurePixmap)
            self.qtLastPathPoint = None
            self.qtPathDrawnCount = 0
            return True
        except Exception:
            logging.exception("Could not clear Volume Sculpt Qt overlay")
            self.qtOverlayFailed = True
            self._destroyQtOverlay()
            return False

    def _drawQtPathSegment(self, p0, p1):
        if p0 is None or p1 is None or p0 == p1:
            return
        painter = qt.QPainter(self.qtPathPixmap)
        try:
            painter.setRenderHint(qt.QPainter.Antialiasing, True)
            pen = qt.QPen(qt.QColor(255, 220, 0))
            pen.setWidthF(2.0)
            painter.setPen(pen)
            painter.drawLine(self._vtkToQtPoint(p0), self._vtkToQtPoint(p1))
        finally:
            painter.end()
        self.qtPathLabel.setPixmap(self.qtPathPixmap)

    def _drawQtClosure(self, startPoint, currentPoint, visible):
        self.qtClosurePixmap.fill(qt.Qt.transparent)
        if visible and startPoint is not None and currentPoint is not None and startPoint != currentPoint:
            painter = qt.QPainter(self.qtClosurePixmap)
            try:
                painter.setRenderHint(qt.QPainter.Antialiasing, True)
                pen = qt.QPen(qt.QColor(90, 240, 255))
                pen.setWidthF(2.0)
                painter.setPen(pen)
                painter.drawLine(self._vtkToQtPoint(currentPoint), self._vtkToQtPoint(startPoint))
            finally:
                painter.end()
        self.qtClosureLabel.setPixmap(self.qtClosurePixmap)

    def _updateQtOverlay(self):
        if not self.lassoPoints or not self._ensureQtOverlay():
            return False
        try:
            # Draw only newly accepted contour segments. Keep an integer count so
            # the per-event work stays O(1) as the lasso grows (no list search and no
            # rebuilding of the already drawn path).
            if self.qtPathDrawnCount <= 0:
                self.qtPathDrawnCount = 1
                self.qtLastPathPoint = self.lassoPoints[0]
            startIndex = max(self.qtPathDrawnCount, 1)
            for index in range(startIndex, len(self.lassoPoints)):
                self._drawQtPathSegment(self.lassoPoints[index - 1], self.lassoPoints[index])
            self.qtPathDrawnCount = len(self.lassoPoints)
            if self.lassoPoints:
                self.qtLastPathPoint = self.lassoPoints[-1]

            current = self.lassoCurrentPoint or self.lassoPoints[-1]
            # If the cursor is between accepted samples, draw that short transient tail
            # on the closure overlay together with the cyan closure line. This keeps the
            # visible endpoint attached to the mouse without modifying the persistent pixmap.
            showClosure = bool(self.liveClosureCheckBox.checked) if hasattr(self, "liveClosureCheckBox") else True
            self.qtClosurePixmap.fill(qt.Qt.transparent)
            painter = qt.QPainter(self.qtClosurePixmap)
            try:
                painter.setRenderHint(qt.QPainter.Antialiasing, True)
                lastStored = self.lassoPoints[-1]
                if current != lastStored:
                    tailPen = qt.QPen(qt.QColor(255, 220, 0))
                    tailPen.setWidthF(2.0)
                    painter.setPen(tailPen)
                    painter.drawLine(self._vtkToQtPoint(lastStored), self._vtkToQtPoint(current))
                if showClosure and len(self.lassoPoints) >= 1 and current != self.lassoPoints[0]:
                    closurePen = qt.QPen(qt.QColor(90, 240, 255))
                    closurePen.setWidthF(2.0)
                    painter.setPen(closurePen)
                    painter.drawLine(self._vtkToQtPoint(current), self._vtkToQtPoint(self.lassoPoints[0]))
            finally:
                painter.end()
            self.qtClosureLabel.setPixmap(self.qtClosurePixmap)
            return True
        except Exception:
            logging.exception("Volume Sculpt Qt overlay update failed; using VTK fallback")
            self.qtOverlayFailed = True
            self._destroyQtOverlay()
            return False

    def _destroyQtOverlay(self):
        for label in (self.qtPathLabel, self.qtClosureLabel):
            if label:
                try:
                    label.hide()
                    label.setParent(None)
                    label.deleteLater()
                except Exception:
                    pass
        self.qtPathLabel = None
        self.qtClosureLabel = None
        self.qtPathPixmap = None
        self.qtClosurePixmap = None
        self.qtOverlayWidgetWidth = 0
        self.qtOverlayWidgetHeight = 0
        self.qtOverlayRenderWidth = 0
        self.qtOverlayRenderHeight = 0
        self.qtLastPathPoint = None
        self.qtPathDrawnCount = 0

    def _ensureOverlayActors(self):
        if not self.activeRenderer:
            return
        if not self.overlayActor:
            coord = vtk.vtkCoordinate()
            coord.SetCoordinateSystemToDisplay()

            self.overlayPoints = vtk.vtkPoints()
            self.overlayLines = vtk.vtkCellArray()
            self.overlayPolyData = vtk.vtkPolyData()
            self.overlayPolyData.SetPoints(self.overlayPoints)
            self.overlayPolyData.SetLines(self.overlayLines)
            self.overlayMapper = vtk.vtkPolyDataMapper2D()
            self.overlayMapper.SetTransformCoordinate(coord)
            self.overlayMapper.SetInputData(self.overlayPolyData)
            self.overlayActor = vtk.vtkActor2D()
            self.overlayActor.SetMapper(self.overlayMapper)
            self.overlayActor.GetProperty().SetLineWidth(2.0)
            self.overlayActor.GetProperty().SetColor(1.0, 0.85, 0.0)
            self.activeRenderer.AddActor2D(self.overlayActor)

            # Separate actor for the live current->start closing edge so it is
            # visually obvious which segment will become the straight cut.
            closureCoord = vtk.vtkCoordinate()
            closureCoord.SetCoordinateSystemToDisplay()
            self.closurePoints = vtk.vtkPoints()
            self.closureLines = vtk.vtkCellArray()
            self.closurePolyData = vtk.vtkPolyData()
            self.closurePolyData.SetPoints(self.closurePoints)
            self.closurePolyData.SetLines(self.closureLines)
            self.closureMapper = vtk.vtkPolyDataMapper2D()
            self.closureMapper.SetTransformCoordinate(closureCoord)
            self.closureMapper.SetInputData(self.closurePolyData)
            self.closureActor = vtk.vtkActor2D()
            self.closureActor.SetMapper(self.closureMapper)
            self.closureActor.GetProperty().SetLineWidth(2.0)
            self.closureActor.GetProperty().SetColor(0.35, 0.95, 1.0)
            self.activeRenderer.AddActor2D(self.closureActor)

    def _updateOverlay(self, forceRender=False):
        if not self.activeRenderer or not self.lassoPoints:
            return

        # Preferred V1.0.10 path: a QWidget/QPixmap overlay updates independently
        # from VTK, so even a heavy CTA threshold rendering is not re-rendered while
        # the user traces the lasso. The VTK code below is retained as a fallback.
        if self._updateQtOverlay():
            return

        if self.originalDesiredUpdateRate is None and self.interactor:
            try:
                self.originalDesiredUpdateRate = float(self.interactor.GetDesiredUpdateRate())
                self.interactor.SetDesiredUpdateRate(max(30.0, float(self.overlayTargetFps)))
            except Exception:
                self.originalDesiredUpdateRate = None
        self._ensureOverlayActors()
        if not self.overlayActor:
            return

        # Build only the display overlay here. The stored lasso points remain the
        # authoritative contour and are simplified later when applying the cut.
        displayPoints = list(self.lassoPoints)
        current = self.lassoCurrentPoint or displayPoints[-1]
        if current != displayPoints[-1]:
            displayPoints.append(current)

        self.overlayPoints.Reset()
        for x, y in displayPoints:
            self.overlayPoints.InsertNextPoint(float(x), float(y), 0.0)
        self.overlayLines.Reset()
        if len(displayPoints) >= 2:
            self.overlayLines.InsertNextCell(len(displayPoints))
            for i in range(len(displayPoints)):
                self.overlayLines.InsertCellPoint(i)
        self.overlayPoints.Modified()
        self.overlayLines.Modified()
        self.overlayPolyData.Modified()

        showClosure = bool(self.liveClosureCheckBox.checked) if hasattr(self, "liveClosureCheckBox") else True
        self.closureActor.SetVisibility(showClosure and len(displayPoints) >= 2)
        if showClosure and len(displayPoints) >= 2:
            startPoint = displayPoints[0]
            endPoint = current
            self.closurePoints.Reset()
            self.closurePoints.InsertNextPoint(float(endPoint[0]), float(endPoint[1]), 0.0)
            self.closurePoints.InsertNextPoint(float(startPoint[0]), float(startPoint[1]), 0.0)
            self.closureLines.Reset()
            self.closureLines.InsertNextCell(2)
            self.closureLines.InsertCellPoint(0)
            self.closureLines.InsertCellPoint(1)
            self.closurePoints.Modified()
            self.closureLines.Modified()
            self.closurePolyData.Modified()

        # Compatibility fallback only: a full RenderWindow.Render also re-renders
        # the volume, so cap it. Normal V1.0.10 operation returns through the Qt
        # overlay path above and never reaches this render loop while drawing.
        now = time.perf_counter()
        minInterval = 1.0 / max(float(self.overlayTargetFps), 1.0)
        if forceRender or (now - self.overlayLastRenderTime) >= minInterval:
            self.overlayLastRenderTime = now
            self.activeRenderer.GetRenderWindow().Render()

    def _removeOverlay(self):
        # Qt overlays require no 3D redraw; simply remove the child labels.
        self._destroyQtOverlay()
        if self.activeRenderer:
            changed = False
            for actor in (self.overlayActor, self.closureActor):
                if actor:
                    try:
                        self.activeRenderer.RemoveActor2D(actor)
                        changed = True
                    except Exception:
                        pass
            if changed:
                try:
                    self.activeRenderer.GetRenderWindow().Render()
                except Exception:
                    pass
        self.overlayActor = None
        self.overlayMapper = None
        self.overlayPolyData = None
        self.overlayPoints = None
        self.overlayLines = None
        self.closureActor = None
        self.closureMapper = None
        self.closurePolyData = None
        self.closurePoints = None
        self.closureLines = None
        self.overlayLastRenderTime = 0.0

    def _displayToWorld(self, x, y, z):
        r = self.activeRenderer
        r.SetDisplayPoint(float(x), float(y), float(z))
        r.DisplayToWorld()
        w = r.GetWorldPoint()
        if abs(w[3]) < 1e-12:
            raise RuntimeError("Invalid display-to-world transform.")
        return (w[0] / w[3], w[1] / w[3], w[2] / w[3])

    def _worldToImageMatrix(self):
        # Slicer stores volume geometry in IJK->RAS. vtkImageData may also have
        # a non-default origin/spacing, so convert world RAS to vtkImageData
        # physical coordinates rather than assuming IJK == image coordinates.
        ijkToRAS = vtk.vtkMatrix4x4()
        self.volumeNode.GetIJKToRASMatrix(ijkToRAS)
        ijkToWorld = vtk.vtkMatrix4x4()
        ijkToWorld.DeepCopy(ijkToRAS)

        parentTransform = self.volumeNode.GetParentTransformNode()
        if parentTransform:
            if not parentTransform.IsTransformToWorldLinear():
                raise RuntimeError("Non-linear parent transforms are not supported in Volume Sculpt V1. Harden the transform first.")
            parentToWorld = vtk.vtkMatrix4x4()
            if not parentTransform.GetMatrixTransformToWorld(parentToWorld):
                raise RuntimeError("Could not obtain a linear parent transform to world.")
            combined = vtk.vtkMatrix4x4()
            vtk.vtkMatrix4x4.Multiply4x4(parentToWorld, ijkToRAS, combined)
            ijkToWorld.DeepCopy(combined)

        worldToIJK = vtk.vtkMatrix4x4()
        vtk.vtkMatrix4x4.Invert(ijkToWorld, worldToIJK)

        imageData = self.volumeNode.GetImageData()
        origin = imageData.GetOrigin()
        spacing = imageData.GetSpacing()
        ijkToImagePhysical = vtk.vtkMatrix4x4()
        ijkToImagePhysical.Identity()
        ijkToImagePhysical.SetElement(0, 0, spacing[0])
        ijkToImagePhysical.SetElement(1, 1, spacing[1])
        ijkToImagePhysical.SetElement(2, 2, spacing[2])
        ijkToImagePhysical.SetElement(0, 3, origin[0])
        ijkToImagePhysical.SetElement(1, 3, origin[1])
        ijkToImagePhysical.SetElement(2, 3, origin[2])

        worldToImagePhysical = vtk.vtkMatrix4x4()
        vtk.vtkMatrix4x4.Multiply4x4(ijkToImagePhysical, worldToIJK, worldToImagePhysical)
        return worldToImagePhysical

    def _applyLasso(self, points):
        if self.mask is None:
            raise RuntimeError("Preview is not initialized.")
        nearPoints = [self._displayToWorld(x, y, 0.0) for x, y in points]
        farPoints = [self._displayToWorld(x, y, 1.0) for x, y in points]
        frustumWorld = build_closed_frustum(nearPoints, farPoints)
        frustumIJK = transform_polydata(frustumWorld, self._worldToImageMatrix())

        imageData = self.volumeNode.GetImageData()
        selectionMask = polydata_to_mask(
            frustumIJK,
            imageData.GetExtent(),
            self.maskShape,
            imageData.GetOrigin(),
            imageData.GetSpacing(),
        )
        if not np.any(selectionMask):
            raise RuntimeError("The lasso did not intersect the source volume. Try a larger contour or reset the 3D camera.")

        self._pushUndo()
        if self.keepButton.checked:
            self.mask &= selectionMask
            actionName = "Keep"
        else:
            self.mask &= ~selectionMask
            actionName = "Remove"
        self.redoStack = []
        self._refreshPreview()
        retained = 100.0 * float(np.count_nonzero(self.mask)) / float(self.mask.size)
        self.statusLabel.text = f"{actionName} applied · {retained:.2f}% retained"
        self._updateButtons()

    def _packMask(self):
        return np.packbits(self.mask.reshape(-1), bitorder="little")

    def _unpackMask(self, packed):
        arr = np.unpackbits(packed, count=int(np.prod(self.maskShape)), bitorder="little")
        return arr.reshape(self.maskShape).astype(bool, copy=False)

    def _pushUndo(self):
        self.undoStack.append(self._packMask())
        if len(self.undoStack) > self.maxUndo:
            self.undoStack.pop(0)

    def undo(self):
        if not self.undoStack or self.mask is None:
            return
        self.redoStack.append(self._packMask())
        self.mask = self._unpackMask(self.undoStack.pop())
        self._refreshPreview()
        self.statusLabel.text = "Undo applied."
        self._updateButtons()

    def redo(self):
        if not self.redoStack or self.mask is None:
            return
        self.undoStack.append(self._packMask())
        self.mask = self._unpackMask(self.redoStack.pop())
        self._refreshPreview()
        self.statusLabel.text = "Redo applied."
        self._updateButtons()

    def resetMask(self):
        if self.mask is None:
            return
        self._pushUndo()
        self.redoStack = []
        self.mask[:] = True
        self._refreshPreview()
        self.statusLabel.text = "Sculpt mask reset."
        self._updateButtons()

    def _refreshPreview(self):
        if self.mask is None or not self.previewNode:
            return
        source = slicer.util.arrayFromVolume(self.volumeNode)
        preview = slicer.util.arrayFromVolume(self.previewNode)
        np.copyto(preview, source)
        preview[~self.mask] = self.hiddenValue
        slicer.util.arrayFromVolumeModified(self.previewNode)
        self._forceHiddenValueTransparent()
        if self.previewVRDisplayNode:
            self.previewVRDisplayNode.SetVisibility(True)

    def _scalarOpacityFunction(self):
        # Export what the user is currently seeing in VolumeSculpt Preview, including
        # the live Shift/Opacity adjustment, rather than the untouched source rendering.
        displayNode = self.previewVRDisplayNode or self.originalVRDisplayNode
        if not displayNode or not displayNode.GetVolumePropertyNode():
            return None
        return displayNode.GetVolumePropertyNode().GetVolumeProperty().GetScalarOpacity()

    def _buildOpacityLookup(self, sourceArray):
        opacity = self._scalarOpacityFunction()
        if not opacity:
            raise RuntimeError("No volume rendering scalar-opacity function is available.")
        dataMin = float(np.min(sourceArray))
        dataMax = float(np.max(sourceArray))
        dtype = sourceArray.dtype
        if np.issubdtype(dtype, np.integer):
            lo = int(np.floor(dataMin))
            hi = int(np.ceil(dataMax))
            span = hi - lo
            if span <= 200000:
                xs = np.arange(lo, hi + 1, dtype=np.int64)
                ys = np.fromiter((opacity.GetValue(float(x)) for x in xs), dtype=np.float32, count=len(xs))
                return ("integer", lo, ys)
        xs = np.linspace(dataMin, dataMax, 16384, dtype=np.float64)
        ys = np.fromiter((opacity.GetValue(float(x)) for x in xs), dtype=np.float32, count=len(xs))
        return ("sampled", xs, ys)

    def _exportSegment(self, segmentName):
        scene = slicer.mrmlScene
        existingIDs = {scene.GetNthNode(i).GetID() for i in range(scene.GetNumberOfNodes())}
        labelNode = segmentationNode = None
        committed = False
        try:
            labelName = slicer.mrmlScene.GenerateUniqueName(segmentName + " label")
            volumesLogic = slicer.modules.volumes.logic()
            if hasattr(volumesLogic, "CreateAndAddLabelVolume"):
                labelNode = volumesLogic.CreateAndAddLabelVolume(self.volumeNode, labelName)
            else:
                labelNode = volumesLogic.CreateLabelVolume(slicer.mrmlScene, self.volumeNode, labelName)
            if not labelNode:
                raise RuntimeError("Could not create an intermediate labelmap volume.")

            labelArray = slicer.util.arrayFromVolume(labelNode)
            labelArray[:] = 0
            sourceArray = slicer.util.arrayFromVolume(self.volumeNode)

            if self.useOpacityCheckBox.checked:
                if self.thresholdRenderingEnabled:
                    # In density-threshold mode export the exact numeric range instead of
                    # re-sampling the piecewise opacity curve. This makes CTA vessel masks
                    # reproducible and independent of rendering interpolation details.
                    low = min(float(self.thresholdMinimum), float(self.thresholdMaximum))
                    high = max(float(self.thresholdMinimum), float(self.thresholdMaximum))
                    for k in range(sourceArray.shape[0]):
                        visible = (sourceArray[k] >= low) & (sourceArray[k] <= high)
                        labelArray[k] = (self.mask[k] & visible).astype(labelArray.dtype, copy=False)
                else:
                    lookup = self._buildOpacityLookup(sourceArray)
                    threshold = float(self.opacityThresholdSpin.value)
                    for k in range(sourceArray.shape[0]):
                        if lookup[0] == "integer":
                            lo, ys = lookup[1], lookup[2]
                            indices = sourceArray[k].astype(np.int64, copy=False) - lo
                            visible = ys[indices] >= threshold
                        else:
                            xs, ys = lookup[1], lookup[2]
                            visible = np.interp(sourceArray[k], xs, ys) >= threshold
                        labelArray[k] = (self.mask[k] & visible).astype(labelArray.dtype, copy=False)
            else:
                labelArray[:] = self.mask.astype(labelArray.dtype, copy=False)

            slicer.util.arrayFromVolumeModified(labelNode)
            exportedVoxelCount = int(np.count_nonzero(labelArray))
            if not exportedVoxelCount:
                raise RuntimeError("The exported mask is empty. Check the sculpt and filtering settings.")

            segmentationNode = scene.AddNewNodeByClass(
                "vtkMRMLSegmentationNode", scene.GenerateUniqueName(segmentName)
            )
            segmentationNode.CreateDefaultDisplayNodes()
            segmentationNode.SetAndObserveTransformNodeID(self.volumeNode.GetTransformNodeID())
            segmentationNode.SetReferenceImageGeometryParameterFromVolumeNode(self.volumeNode)
            logic = slicer.modules.segmentations.logic()
            if not logic.ImportLabelmapToSegmentationNode(labelNode, segmentationNode):
                raise RuntimeError("Labelmap import to segmentation failed.")
            segmentation = segmentationNode.GetSegmentation()
            if segmentation.GetNumberOfSegments() != 1:
                raise RuntimeError("Expected one non-empty segment after labelmap import.")
            segment = segmentation.GetSegment(segmentation.GetNthSegmentID(0))
            segment.SetName(segmentName)
            if not segmentationNode.CreateClosedSurfaceRepresentation():
                raise RuntimeError("Could not create a closed surface for the segment.")
            segmentationNode.GetDisplayNode().SetVisibility(True)
            segmentationNode.GetDisplayNode().SetVisibility3D(True)
            committed = True
            return exportedVoxelCount
        finally:
            # Collect only this export's nodes. Never infer ownership by name
            # or remove unrelated nodes that happened to appear during import.
            for node in (labelNode, None if committed else segmentationNode):
                if node and node.GetID() not in existingIDs:
                    owned = [node]
                    for i in range(node.GetNumberOfDisplayNodes()):
                        display = node.GetNthDisplayNode(i)
                        if display and display.GetID() not in existingIDs:
                            owned.append(display)
                    self._removeOwnedNodes(owned)

    def createSegment(self):
        try:
            if self.mask is None or not self.volumeNode:
                raise RuntimeError("Initialize and sculpt a volume first.")
            segmentName = self.segmentNameEdit.text.strip() or "VolumeSculpt segment"
            exportedVoxelCount = self._exportSegment(segmentName)
            if self.hidePreviewAfterSegment.checked and self.previewVRDisplayNode:
                self.previewVRDisplayNode.SetVisibility(False)

            self.statusLabel.text = f"Created segmentation '{segmentName}' from {exportedVoxelCount:,} voxels."
            slicer.util.infoDisplay(
                f"Segment created successfully:\n{segmentName}\n\n"
                "You can continue editing it in Segment Editor.",
                windowTitle="Volume Sculpt",
            )
        except Exception as exc:
            logging.exception("Create Segment failed")
            slicer.util.errorDisplay(str(exc), windowTitle="Volume Sculpt")
            self.statusLabel.text = f"Create Segment failed: {exc}"

    def _updateButtons(self):
        ready = self.mask is not None and self.previewNode is not None
        self.initializeButton.enabled = self.volumeNode is not None
        self.initializeButton.text = "Rebuild preview" if ready else "Initialize preview"
        if self.volumeNode is None:
            self.statusLabel.text = "Select a source volume."
        if hasattr(self, "lassoButton"):
            self.lassoButton.enabled = ready
        if hasattr(self, "undoButton"):
            self.undoButton.enabled = bool(self.undoStack)
            self.redoButton.enabled = bool(self.redoStack)
            self.resetButton.enabled = ready
            self.createSegmentButton.enabled = ready
        if hasattr(self, "shiftSlider"):
            self.shiftSlider.enabled = ready and bool(self.renderBaselineScalarOpacity) and not self.thresholdRenderingEnabled
            self._updateExportSummary()
            self.renderOpacitySlider.enabled = ready and bool(self.renderBaselineScalarOpacity)
            self.resetRenderingButton.enabled = ready and bool(self.renderBaselineScalarOpacity)
