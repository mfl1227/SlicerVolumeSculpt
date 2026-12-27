from pathlib import Path

source = (Path(__file__).resolve().parents[1] / "VolumeSculpt" / "VolumeSculpt.py").read_text()

assert "class _SliderWheelEventFilter" in source
for name in ("self.shiftSlider", "self.renderOpacitySlider", "self.thresholdMinSlider", "self.thresholdMaxSlider"):
    assert name in source

start = source.index("    def _updateQtOverlay(self):")
end = source.index("    def _destroyQtOverlay(self):", start)
qt_overlay_body = source[start:end]
assert "RenderWindow().Render" not in qt_overlay_body
assert ".Render()" not in qt_overlay_body
assert "qtPathDrawnCount" in qt_overlay_body
print("Qt overlay/wheel static regression test passed")
