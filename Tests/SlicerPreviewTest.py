"""Run in a fresh GUI process: Slicer --disable-settings --ignore-slicerrc
--additional-module-path /path/to/VolumeSculpt --python-script /path/to/Tests/SlicerPreviewTest.py
"""
import unittest
from unittest.mock import patch

import numpy as np
import qt
import slicer


class PreviewTest(unittest.TestCase):
    def setUp(self):
        slicer.util.selectModule("VolumeSculpt")
        self.w = slicer.modules.volumesculpt.widgetRepresentation().self()
        self.scene = slicer.mrmlScene
        self.vr = slicer.modules.volumerendering.logic()
        errors = patch.object(slicer.util, "errorDisplay")
        self.errors = errors.start()
        self.addCleanup(errors.stop)
        self.addCleanup(setattr, self.w.useOpacityCheckBox, "checked", self.w.useOpacityCheckBox.checked)
        self.addCleanup(self.w.volumeSelector.setCurrentNode, None)

    def volume(self, name="source", dtype=np.int32):
        node = self.scene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", name)
        data = np.linspace(-3024, 3071, 4096).reshape(16, 16, 16).astype(dtype)
        slicer.util.updateVolumeFromArray(node, data)
        node.CreateDefaultDisplayNodes()
        return node

    def initialize(self, node):
        self.w.volumeSelector.setCurrentNode(node)
        self.w.initializeButton.click()
        self.errors.assert_not_called()
        self.assertTrue(self.w.lassoButton.checked)

    def test_advanced_layout_preserves_preview(self):
        w = self.w
        self.assertTrue(w.advancedBox.collapsed)
        self.initialize(self.volume())
        panel = w.advancedBox
        self.addCleanup(setattr, panel, "collapsed", True)
        self.assertEqual(w.createSegmentButton.text, "Create Segment")
        primary = (w.volumeSelector, w.initializeButton, w.liveClosureCheckBox,
                   w.trackingCombo, w.lassoButton, w.undoButton, w.redoButton,
                   w.resetButton, w.renderOpacitySlider, w.createSegmentButton, w.statusLabel)
        secondary = (w.shiftSlider, w.thresholdRenderingCheckBox, w.thresholdMinSlider,
                     w.thresholdMaxSlider, w.resetRenderingButton, w.useOpacityCheckBox,
                     w.opacityThresholdSpin, w.segmentNameEdit, w.hidePreviewAfterSegment)
        w.thresholdRenderingCheckBox.checked = True
        w.thresholdMinSlider.value = 180
        w.thresholdMaxSlider.value = 800
        w._pushUndo()
        preview, mask = w.previewNode, w.mask.copy()
        for collapsed in (True, False, True):
            panel.collapsed = collapsed
            slicer.app.processEvents()
            for item in primary:
                self.assertTrue(item.isVisible(), str(item))
            for item in secondary:
                self.assertEqual(item.isVisible(), not collapsed, str(item))
            self.assertEqual((w.thresholdMinimum, w.thresholdMaximum), (180, 800))
            self.assertEqual(len(w.undoStack), 1)
            self.assertEqual(w.previewNode, preview)
            np.testing.assert_array_equal(w.mask, mask)

    def test_compact_lasso_and_preview_actions(self):
        w = self.w
        self.assertEqual(w.initializeButton.text, "Initialize preview")
        self.assertFalse(w.initializeButton.enabled)
        self.assertEqual(w.lassoButton.text, "Sculpt mode OFF")
        self.assertTrue(w.keepButton.checked)
        self.assertFalse(w.removeButton.checked)
        self.addCleanup(w.keepButton.click)
        self.initialize(self.volume())
        self.assertEqual(w.initializeButton.text, "Rebuild preview")
        self.assertEqual(w.lassoButton.text, "Sculpt mode ON")
        self.assertEqual(w.statusLabel.text, "Preview ready")
        self.assertTrue(w.shortcutLabel.isVisible())
        self.assertEqual(w.shortcutLabel.text, "S + left-drag")
        for button, other in ((w.removeButton, w.keepButton), (w.keepButton, w.removeButton)):
            button.click()
            button.click()
            self.assertTrue(button.checked)
            self.assertFalse(other.checked)
        w.lassoButton.click()
        self.assertFalse(w.shortcutLabel.enabled)
        self.assertFalse(w.observerTags)
        w.lassoButton.click()
        self.assertTrue(w.shortcutLabel.enabled)
        self.assertEqual(len(w.observerTags), 5)
        w.volumeSelector.setCurrentNode(None)
        self.assertEqual(w.initializeButton.text, "Initialize preview")
        self.assertFalse(w.initializeButton.enabled)

    def test_export_summary_and_rendering_state(self):
        w = self.w
        self.assertEqual(w.exportSummary.text, "")
        self.initialize(self.volume())
        self.addCleanup(setattr, w.opacityThresholdSpin, "value", 0.020)
        w.useOpacityCheckBox.checked = True
        w.opacityThresholdSpin.value = 0.123
        self.assertTrue(w.advancedBox.collapsed)
        self.assertTrue(w.exportSummary.isVisible())
        self.assertEqual(w.exportSummary.text, "Export: Mask ∩ opacity ≥ 0.123")
        w.shiftSlider.value = 1
        self.assertIn("Shift", w.advancedBox.text)
        w.thresholdRenderingCheckBox.checked = True
        w.thresholdMinSlider.value = 180
        w.thresholdMaxSlider.value = 800
        self.assertEqual(w.exportSummary.text, "Export: Mask ∩ 180–800")
        self.assertIn("180–800", w.advancedBox.text)
        self.assertFalse(w.opacityThresholdSpin.enabled)
        self.assertEqual(w.useOpacityCheckBox.text, "Filter by density range")
        w.useOpacityCheckBox.click()
        self.assertEqual(w.exportSummary.text, "Export: Mask only")
        self.assertIn("180–800", w.advancedBox.text)
        w.resetRenderingButton.click()
        self.assertEqual(w.advancedBox.text, "Advanced")
        self.assertFalse(w.opacityThresholdSpin.enabled)
        w.useOpacityCheckBox.click()
        self.assertTrue(w.opacityThresholdSpin.enabled)
        self.assertEqual(w.exportSummary.text, "Export: Mask ∩ opacity ≥ 0.123")
        w.volumeSelector.setCurrentNode(None)
        self.assertEqual(w.exportSummary.text, "")
        self.assertFalse(w.opacityThresholdSpin.enabled)

    def test_active_actions_have_visible_theme_highlight(self):
        w = self.w
        window = slicer.util.mainWindow()
        self.addCleanup(window.resize, window.width, window.height)
        window.resize(1200, 790)
        slicer.app.processEvents()
        self.initialize(self.volume())
        self.addCleanup(w.keepButton.click)
        self.assertTrue(w.advancedBox.collapsed)

        def highlighted(button):
            slicer.app.processEvents()
            self.assertEqual(button.visibleRegion().boundingRect().height(), button.height)
            image = button.grab().toImage()
            # Sample a blank area to the left of the text, avoiding the border.
            color = image.pixelColor(image.width() // 10, image.height() // 2)
            return color.name() == button.palette.color(qt.QPalette.Highlight).name()

        self.assertTrue(highlighted(w.keepButton))
        self.assertFalse(highlighted(w.removeButton))
        w.removeButton.click()
        self.assertFalse(highlighted(w.keepButton))
        self.assertTrue(highlighted(w.removeButton))
        self.assertTrue(highlighted(w.lassoButton))
        self.assertTrue(highlighted(w.createSegmentButton))
        w.lassoButton.click()
        self.assertFalse(highlighted(w.lassoButton))

    def test_ct_preview_range(self):
        source = self.volume()
        original = slicer.util.arrayFromVolume(source).copy()
        self.initialize(source)
        w = self.w
        w.mask[1:6] = False
        w._refreshPreview()
        preview = slicer.util.arrayFromVolume(w.previewNode)
        np.testing.assert_array_equal(original, slicer.util.arrayFromVolume(source))
        np.testing.assert_array_equal(preview[w.mask], original[w.mask])
        self.assertTrue(np.all(preview[~w.mask] == w.hiddenValue))
        self.assertEqual(w._scalarOpacityFunction().GetValue(w.hiddenValue), 0)
        # CTChest uses int32 storage for a small HU interval. An INT_MIN
        # sentinel destroys the GPU lookup table's useful resolution.
        self.assertEqual(w.hiddenValue, -3025)
        self.assertEqual(w._chooseHiddenValue(np.array([0, 20], np.uint16)), 21)
        self.assertEqual(w._chooseHiddenValue(np.array([-32768, 5], np.int16)), 6)

    def preview_nodes(self):
        w = self.w
        return [w.previewNode, w.previewNode.GetDisplayNode(), w.previewVRDisplayNode,
                w.previewVRDisplayNode.GetVolumePropertyNode()]

    def test_exit_reenter_and_switch(self):
        source = self.volume()
        other = self.volume("other")
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(True)
        self.initialize(source)
        w = self.w
        w.mask[0] = False
        w._refreshPreview()
        old = self.preview_nodes()
        slicer.util.selectModule("Welcome")
        self.assertTrue(original.GetVisibility())
        self.assertFalse(old[2].GetVisibility())
        self.assertFalse(w.observerTags)
        slicer.util.selectModule("VolumeSculpt")
        self.assertFalse(original.GetVisibility())
        self.assertTrue(old[2].GetVisibility())
        self.assertFalse(w.mask[0].any())
        w.volumeSelector.setCurrentNode(other)
        self.assertTrue(original.GetVisibility())
        self.assertTrue(all(not n.GetScene() for n in old))
        self.assertIsNotNone(original.GetVolumePropertyNode())

    def test_rebuild_preserves_original_and_shared_property(self):
        source = self.volume()
        other = self.volume("other")
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(True)
        self.initialize(source)
        for _ in range(3):
            old = self.preview_nodes()
            self.initialize(source)
            self.assertTrue(self.w.originalVRWasVisible)
            self.assertTrue(all(not n.GetScene() for n in old))
        shared = self.w.previewVRDisplayNode.GetVolumePropertyNode()
        consumer = self.vr.CreateDefaultVolumeRenderingNodes(other)
        consumer.SetAndObserveVolumePropertyNodeID(shared.GetID())
        self.w.volumeSelector.setCurrentNode(None)
        self.assertEqual(consumer.GetVolumePropertyNode(), shared)
        self.assertTrue(original.GetVisibility())

    def test_absent_and_hidden_source_rendering(self):
        source = self.volume()
        self.initialize(source)
        self.assertIsNone(self.vr.GetFirstVolumeRenderingDisplayNode(source))
        self.w.volumeSelector.setCurrentNode(None)
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(False)
        self.initialize(source)
        self.w.volumeSelector.setCurrentNode(None)
        self.assertFalse(original.GetVisibility())
        self.assertEqual(original.GetScene(), self.scene)

    def test_manual_preview_removal(self):
        source = self.volume()
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(True)
        self.initialize(source)
        old = self.preview_nodes()
        self.scene.RemoveNode(old[0])
        slicer.app.processEvents()
        self.assertFalse(self.w.observerTags)
        self.assertIsNone(self.w.mask)
        self.assertTrue(original.GetVisibility())
        self.assertTrue(all(not n.GetScene() for n in old))

    def test_scene_close_during_stroke(self):
        self.initialize(self.volume())
        w = self.w
        w.interactor.SetKeyEventInformation(0, 0, "s", 0, "s")
        w.interactor.KeyPressEvent()
        w.interactor.LeftButtonPressEvent()
        self.assertTrue(w.drawing)
        self.scene.Clear(0)
        self.assertFalse(w.observerTags)
        self.assertIsNone(w.qtPathLabel)
        self.assertIsNone(w.previewNode)
        self.assertIsNone(w.volumeNode)
        self.assertIsNone(w.mask)

    def node_ids(self):
        return {self.scene.GetNthNode(i).GetID() for i in range(self.scene.GetNumberOfNodes())}

    def assert_inactive(self):
        w = self.w
        self.assertIsNone(w.mask)
        self.assertIsNone(w.previewNode)
        self.assertIsNone(w.previewVRDisplayNode)
        self.assertFalse(w.observerTags)
        for control in (w.lassoButton, w.resetButton, w.createSegmentButton,
                        w.undoButton, w.redoButton, w.thresholdRenderingCheckBox):
            self.assertFalse(control.enabled)

    def test_invalid_input_has_no_side_effects(self):
        source = self.volume(dtype=np.int32)
        data = slicer.util.arrayFromVolume(source)
        data[0, 0, :2] = [np.iinfo(np.int32).min, np.iinfo(np.int32).max]
        slicer.util.arrayFromVolumeModified(source)
        self.w.volumeSelector.setCurrentNode(source)
        before = self.node_ids()
        self.w.initializeButton.click()
        self.errors.assert_called_once()
        self.assert_inactive()
        self.assertEqual(before, self.node_ids())

    def test_late_failure_rolls_back_and_allows_retry(self):
        source = self.volume()
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(True)
        self.w.volumeSelector.setCurrentNode(source)
        before = self.node_ids()
        with patch.object(self.w, "_refreshPreview", side_effect=RuntimeError("refresh failed")):
            self.w.initializeButton.click()
        self.errors.assert_called_once()
        self.assertTrue(original.GetVisibility())
        self.assert_inactive()
        self.assertEqual(before, self.node_ids())
        self.errors.reset_mock()
        self.initialize(source)

    def test_rebuild_failure_keeps_previous_sculpt(self):
        source = self.volume()
        original = self.vr.CreateDefaultVolumeRenderingNodes(source)
        original.SetVisibility(True)
        self.initialize(source)
        w = self.w
        w.mask[1] = False
        w._refreshPreview()
        w.resetButton.click()
        w.undoButton.click()
        w.renderOpacitySlider.value = 0.4
        w.thresholdRenderingCheckBox.checked = True
        w.thresholdMinSlider.value = 180
        w.thresholdMaxSlider.value = 800
        before = self.node_ids()
        old = self.preview_nodes()
        with patch.object(w, "_refreshPreview", side_effect=RuntimeError("rebuild failed")):
            w.initializeButton.click()
        self.errors.assert_called_once()
        self.assertEqual(before, self.node_ids())
        self.assertEqual(old, self.preview_nodes())
        self.assertTrue(w.previewVRDisplayNode.GetVisibility())
        self.assertFalse(original.GetVisibility())
        self.assertFalse(w.mask[1].any())
        self.assertTrue(w.redoButton.enabled)
        self.assertTrue(w.lassoButton.checked)
        self.assertAlmostEqual(w.renderOpacitySlider.value, 0.4)
        self.assertTrue(w.thresholdRenderingCheckBox.checked)
        self.assertFalse(w.shiftSlider.enabled)
        self.assertEqual((w.thresholdMinimum, w.thresholdMaximum), (180, 800))
        w.redoButton.click()
        self.assertTrue(w.mask.all())

    def test_failure_while_creating_display(self):
        source = self.volume()
        self.w.volumeSelector.setCurrentNode(source)
        before = self.node_ids()
        create = self.vr.CreateDefaultVolumeRenderingNodes

        def fail_after_creation(volume):
            create(volume)
            raise RuntimeError("display setup interrupted")

        with patch.object(self.vr, "CreateDefaultVolumeRenderingNodes", side_effect=fail_after_creation):
            self.w.initializeButton.click()
        self.errors.assert_called_once()
        self.assert_inactive()
        self.assertEqual(before, self.node_ids())

    def test_partial_observer_registration_rolls_back(self):
        source = self.volume()
        self.w.volumeSelector.setCurrentNode(source)
        before = self.node_ids()
        add = self.w._addAbortableObserver

        def interrupt(event, handler):
            add(event, handler)
            raise RuntimeError("observer setup interrupted")

        with patch.object(self.w, "_addAbortableObserver", side_effect=interrupt):
            self.w.initializeButton.click()
        self.errors.assert_called_once()
        self.assert_inactive()
        self.assertEqual(before, self.node_ids())

    def test_float_preflight(self):
        choose = self.w._chooseHiddenValue
        for values in ([np.nan, 1], [0, np.inf], [1e10, 1e10], [-3e38, 3e38]):
            data = np.array(values, dtype=np.float32)
            try:
                value = choose(data)
            except RuntimeError:
                continue
            self.assertTrue(np.all(np.isfinite(data)))
            self.assertTrue(np.isfinite(value))
            self.assertLess(value, data.min())

    def test_control_setup_failure_restores_previous_settings(self):
        source = self.volume()
        self.initialize(source)
        w = self.w
        w.thresholdRenderingCheckBox.checked = True
        w.thresholdMinSlider.value = 170
        w.thresholdMaxSlider.value = 650
        w.renderOpacitySlider.value = 0.65
        setup = w._configureRenderingAdjustmentControls

        def interrupt(array):
            setup(array)
            raise RuntimeError("controls interrupted")

        with patch.object(w, "_configureRenderingAdjustmentControls", side_effect=interrupt):
            w.initializeButton.click()
        self.errors.assert_called_once()
        self.assertTrue(w.thresholdRenderingCheckBox.checked)
        self.assertTrue(w.thresholdMinSlider.enabled)
        self.assertFalse(w.shiftSlider.enabled)
        self.assertEqual((w.thresholdMinSlider.value, w.thresholdMaxSlider.value), (170, 650))
        self.assertAlmostEqual(w.renderOpacitySlider.value, 0.65)

    def test_export_failures_and_retry(self):
        w = self.w
        self.initialize(self.volume())
        w.useOpacityCheckBox.checked = False
        existing = self.scene.AddNewNodeByClass("vtkMRMLSegmentationNode", "User segmentation")
        existing.CreateDefaultDisplayNodes()
        original = w.mask.copy()
        before = self.node_ids()
        logic = slicer.modules.segmentations.logic()
        real_import = logic.ImportLabelmapToSegmentationNode

        def fail_surface(label, segmentation):
            ok = real_import(label, segmentation)
            segmentation.CreateClosedSurfaceRepresentation = lambda: False
            return ok

        for name, outcome in [("empty", False), ("false", False), ("exception", RuntimeError("import")),
                              ("no segment", True), ("no surface", fail_surface)]:
            with self.subTest(name=name), patch.object(slicer.util, "infoDisplay") as info:
                w.mask[:] = name != "empty"
                self.errors.reset_mock()
                with patch.object(logic, "ImportLabelmapToSegmentationNode", side_effect=outcome
                                  if not isinstance(outcome, bool) else None, return_value=outcome):
                    w.createSegmentButton.click()
                self.errors.assert_called_once()
                info.assert_not_called()
                self.assertEqual(self.node_ids(), before)
                self.assertTrue(w.previewVRDisplayNode.GetVisibility())
        w.mask[:] = original
        self.errors.reset_mock()
        with patch.object(slicer.util, "infoDisplay") as info:
            w.createSegmentButton.click()
            info.assert_called_once()
        self.errors.assert_not_called()
        self.assertTrue(before <= self.node_ids())
        created = [self.scene.GetNodeByID(i) for i in self.node_ids() - before]
        self.assertCountEqual([n.GetClassName() for n in created],
                              ["vtkMRMLSegmentationNode", "vtkMRMLSegmentationDisplayNode"])
        self.assertFalse(w.previewVRDisplayNode.GetVisibility())

    def test_export_filter_exception(self):
        self.initialize(self.volume())
        before = self.node_ids()
        self.w.useOpacityCheckBox.checked = True
        with patch.object(self.w, "_buildOpacityLookup", side_effect=RuntimeError("lookup failed")):
            self.w.createSegmentButton.click()
        self.errors.assert_called_once()
        self.assertEqual(self.node_ids(), before)

    def test_threshold_opacity_range_and_control_state(self):
        w = self.w
        self.initialize(self.volume())
        w.renderOpacitySlider.value = 1.75
        w.thresholdRenderingCheckBox.checked = True
        self.assertEqual(w.renderOpacitySlider.maximum, 1.0)
        self.assertEqual(w.renderOpacityScale, 1.0)
        w.resetButton.click()
        self.assertFalse(w.shiftSlider.enabled)
        self.assertFalse(w.opacityThresholdSpin.enabled)
        w.thresholdRenderingCheckBox.checked = False
        self.assertEqual(w.renderOpacitySlider.maximum, 2.0)
        self.assertAlmostEqual(w.renderOpacitySlider.value, 1.75)
        w.thresholdRenderingCheckBox.checked = True
        w.renderOpacitySlider.value = 0.4
        w.thresholdRenderingCheckBox.checked = False
        self.assertAlmostEqual(w.renderOpacityScale, 0.4)
        w.thresholdRenderingCheckBox.checked = True
        w.resetRenderingButton.click()
        self.assertEqual(w.renderOpacitySlider.maximum, 2.0)
        self.assertTrue(w.opacityThresholdSpin.enabled)
        w.thresholdRenderingCheckBox.checked = True
        self.initialize(self.volume("next"))
        self.assertEqual(w.renderOpacitySlider.maximum, 2.0)
        self.assertTrue(w.opacityThresholdSpin.enabled)
        self.assertTrue(w.shiftSlider.enabled)

    def test_manual_reactivation_failure_has_no_observers(self):
        self.initialize(self.volume())
        w = self.w
        w.lassoButton.checked = False
        add = w._addAbortableObserver

        def interrupt(event, handler):
            add(event, handler)
            raise RuntimeError("interrupted toggle")

        with patch.object(w, "_addAbortableObserver", side_effect=interrupt):
            w.lassoButton.checked = True
        self.errors.assert_called_once()
        self.assertFalse(w.observerTags)
        self.assertIsNone(w.interactor)
        self.assertFalse(w.lassoButton.checked)
        w.lassoButton.checked = True
        self.assertEqual(len(w.observerTags), 5)

    def test_non_linear_transform_is_rejected_before_clone(self):
        import vtk

        source = self.volume()
        parent = self.scene.AddNewNodeByClass("vtkMRMLTransformNode")
        parent.SetAndObserveTransformToParent(vtk.vtkThinPlateSplineTransform())
        source.SetAndObserveTransformNodeID(parent.GetID())
        self.assertFalse(parent.IsTransformToWorldLinear())
        self.w.volumeSelector.setCurrentNode(source)
        before = self.node_ids()
        self.w.initializeButton.click()
        self.errors.assert_called_once()
        self.assertIn("Harden", self.errors.call_args.args[0])
        self.assert_inactive()
        self.assertEqual(before, self.node_ids())

    def test_linear_transform_export_alignment(self):
        import vtk

        source = self.volume()
        parent = self.scene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = vtk.vtkMatrix4x4()
        matrix.SetElement(0, 3, 35)
        parent.SetMatrixTransformToParent(matrix)
        source.SetAndObserveTransformNodeID(parent.GetID())
        source.SetSpacing(0.7, 1.2, 3.0)
        source.SetOrigin(5, -7, 20)
        self.initialize(source)
        w = self.w
        w.useOpacityCheckBox.checked = False
        w.mask[:, :6] = False
        with patch.object(slicer.util, "infoDisplay"):
            w.createSegmentButton.click()
        self.errors.assert_not_called()
        seg = self.scene.GetNthNodeByClass(self.scene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode") - 1,
                                          "vtkMRMLSegmentationNode")
        self.assertEqual(seg.GetTransformNodeID(), parent.GetID())
        sid = seg.GetSegmentation().GetNthSegmentID(0)
        np.testing.assert_array_equal(slicer.util.arrayFromSegmentBinaryLabelmap(seg, sid, source), w.mask)

    def test_preview_promotes_full_range_without_mutating_source(self):
        for dtype in (np.uint8, np.int8, np.uint16, np.int16):
            with self.subTest(dtype=dtype):
                source = self.volume(dtype=dtype)
                array = slicer.util.arrayFromVolume(source)
                info = np.iinfo(dtype)
                array[0, 0, :2] = [info.min, info.max]
                original = array.copy()
                slicer.util.arrayFromVolumeModified(source)
                self.errors.reset_mock()
                self.initialize(source)
                w = self.w
                w.mask[-1] = False
                w._refreshPreview()
                preview = slicer.util.arrayFromVolume(w.previewNode)
                self.assertGreater(preview.dtype.itemsize, original.dtype.itemsize)
                self.assertEqual(w.hiddenValue, int(info.min) - 1)
                self.assertEqual(w._scalarOpacityFunction().GetValue(w.hiddenValue), 0)
                self.assertTrue(np.all(preview[~w.mask] == w.hiddenValue))
                np.testing.assert_array_equal(preview[w.mask], original[w.mask])
                self.assertEqual(slicer.util.arrayFromVolume(source).dtype, original.dtype)
                np.testing.assert_array_equal(slicer.util.arrayFromVolume(source), original)
                w.resetButton.click()
                np.testing.assert_array_equal(preview, original)

    def test_source_changes_invalidate_preview(self):
        w = self.w
        for change in ("spacing", "origin", "pixels", "shape", "parent"):
            with self.subTest(change=change):
                source = self.volume()
                vr = self.vr.CreateDefaultVolumeRenderingNodes(source)
                vr.SetVisibility(True)
                self.initialize(source)
                old = self.preview_nodes()
                source.SetName("Renaming does not change image data")
                self.assertIs(w.previewNode, old[0])
                if change == "spacing":
                    source.SetSpacing(1.2, 1.3, 1.4)
                elif change == "origin":
                    source.SetOrigin(10, 20, 30)
                elif change == "pixels":
                    slicer.util.arrayFromVolume(source)[0, 0, 0] += 1
                    slicer.util.arrayFromVolumeModified(source)
                elif change == "parent":
                    parent = self.scene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
                    source.SetAndObserveTransformNodeID(parent.GetID())
                else:
                    slicer.util.updateVolumeFromArray(source, np.zeros((4, 5, 6), np.int16))
                slicer.app.processEvents()
                self.assert_inactive()
                self.assertTrue(vr.GetVisibility())
                self.assertTrue(all(not n.GetScene() for n in old))
                self.assertEqual(w.volumeNode, source)
                self.initialize(source)
                self.assertEqual(w.mask.shape, slicer.util.arrayFromVolume(source).shape)

    def test_preview_is_not_a_source_and_source_removal_cleans_up(self):
        source = self.volume()
        self.initialize(source)
        old = self.preview_nodes()
        self.w.volumeSelector.setCurrentNode(old[0])
        self.assertIs(self.w.volumeSelector.currentNode(), source)
        self.assertIs(self.w.volumeNode, source)
        self.scene.RemoveNode(source)
        slicer.app.processEvents()
        self.assert_inactive()
        self.assertTrue(all(not n.GetScene() for n in old))

    def start_stroke(self):
        w = self.w
        ir = w.interactor
        ir.SetEventPosition(20, 20)
        ir.SetKeyEventInformation(0, 0, "s", 0, "s")
        ir.KeyPressEvent()
        ir.LeftButtonPressEvent()
        for p in [(180, 20), (180, 140), (20, 140)]:
            ir.SetEventPosition(*p)
            ir.MouseMoveEvent()
        ir.KeyReleaseEvent()
        self.assertTrue(w.drawing)

    def test_retina_resize_does_not_commit_stale_points(self):
        self.initialize(self.volume())
        w = self.w
        self.start_stroke()
        self.assertTrue(w.qtPathLabel.testAttribute(qt.Qt.WA_TransparentForMouseEvents))
        rw = w.threeDView.renderWindow()
        width, height = rw.GetSize()
        point = w._vtkToQtPoint((width / 2, height - 1))
        self.assertAlmostEqual(point.x(), w.threeDView.width / 2)
        self.assertAlmostEqual(point.y(), 0)
        with patch.object(rw, "GetSize", return_value=(width + 100, height)), patch.object(w, "_applyLasso") as cut:
            w.interactor.LeftButtonReleaseEvent()
            cut.assert_not_called()
        self.assertIsNone(w.qtClosureLabel)
        self.assertFalse(w.drawing)
        self.assertFalse(w.undoStack)

    def test_vtk_fallback_restores_rate(self):
        self.initialize(self.volume())
        w = self.w
        rate = w.interactor.GetDesiredUpdateRate()
        with patch.object(w, "_ensureQtOverlay", return_value=False):
            self.start_stroke()
            self.assertIsNotNone(w.overlayActor)
            self.assertIsNotNone(w.closureActor)
            with patch.object(w, "_applyLasso") as cut:
                w.interactor.LeftButtonReleaseEvent()
                cut.assert_called_once()
        self.assertIsNone(w.overlayActor)
        self.assertIsNone(w.closureActor)
        self.assertEqual(w.interactor.GetDesiredUpdateRate(), rate)

    def test_layout_switch_cancels_stroke_and_rebinds(self):
        lm = slicer.app.layoutManager()
        self.addCleanup(lm.setLayout, lm.layout)
        lm.setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)
        self.initialize(self.volume())
        self.start_stroke()
        lm.setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutOneUp3DView)
        slicer.app.processEvents()
        w = self.w
        self.assertFalse(w.drawing)
        self.assertIsNone(w.qtPathLabel)
        self.assertEqual(len(w.observerTags), 5)
        self.assertIs(w.interactor, lm.threeDWidget(0).threeDView().renderWindow().GetInteractor())
        lm.setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutOneUpRedSliceView)
        slicer.app.processEvents()
        self.assertFalse(w.observerTags)
        self.assertFalse(w.lassoButton.checked)

    def test_threshold_stroke_does_not_resize_its_own_view(self):
        lm = slicer.app.layoutManager()
        self.addCleanup(lm.setLayout, lm.layout)
        lm.setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutOneUp3DView)
        self.initialize(self.volume(dtype=np.int16))
        w = self.w
        w.thresholdRenderingCheckBox.checked = True
        w.thresholdMinSlider.value = 180
        w.thresholdMaxSlider.value = 800
        for _ in range(6):
            slicer.app.processEvents()
        initial = w._viewDimensions()
        status = w.statusLabel.text
        self.start_stroke()
        for _ in range(6):
            slicer.app.processEvents()
        self.assertEqual(w._viewDimensions(), initial)
        # A changing word-wrapped dock label can resize the viewport between
        # press and release. Keep the in-panel text stable during the drag.
        self.assertEqual(w.statusLabel.text, status)
        with patch.object(w, "_applyLasso") as cut:
            w.interactor.LeftButtonReleaseEvent()
            cut.assert_called_once()

    def test_overlay_layout_finishes_before_stroke_size_is_locked(self):
        self.initialize(self.volume())
        w = self.w
        clear = w._clearQtOverlayPixmaps
        width, height, rw, rh = w._viewDimensions()
        after = (width + 3, height, rw + 6, rh)
        with patch.object(w, "_viewDimensions", return_value=(width, height, rw, rh)) as dims:
            def reflow():
                clear()
                dims.return_value = after

            with patch.object(w, "_clearQtOverlayPixmaps", side_effect=reflow):
                self.start_stroke()
            with patch.object(w, "_applyLasso") as cut:
                w.interactor.LeftButtonReleaseEvent()
                cut.assert_called_once()
            self.assertIsNone(w.qtPathLabel)


def run_preview_tests():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PreviewTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    slicer.util.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    qt.QTimer.singleShot(500, run_preview_tests)
