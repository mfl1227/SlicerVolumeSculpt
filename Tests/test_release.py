"""Offline release checks, runnable without importing Slicer."""
import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "VolumeSculpt/VolumeSculpt.py").read_text(encoding="utf-8")
meta = dict(re.findall(r'^set\(EXTENSION_(\w+) "([^"]*)"\)', (ROOT / "CMakeLists.txt").read_text(), re.M))
constants = {node.targets[0].id: node.value.value for node in ast.parse(source).body
             if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
             and isinstance(node.value, ast.Constant)}
version = constants["__version__"]
assert re.fullmatch(r"\d+\.\d+\.\d+(-rc\.\d+)?", version)
assert meta["STATUS"] == version
assert meta["CONTRIBUTORS"] == constants["CONTRIBUTORS"]
assert meta["DESCRIPTION"] == constants["DESCRIPTION"]
assert meta["DEPENDS"] == "NA"
assert 'self.parent.dependencies = ["VolumeRendering", "Segmentations"]' in source
assert 'Resources/Icons/${MODULE_NAME}.png' in (ROOT / "VolumeSculpt/CMakeLists.txt").read_text()
assert (ROOT / "VolumeSculpt/Resources/Icons/VolumeSculpt.png").read_bytes().startswith(b"\x89PNG")
assert 'Volume Sculpt V{__version__}' in source
for file in ["README_CN.md", "README.md", "CHANGELOG.md"]:
    doc = (ROOT / file).read_text(encoding="utf-8")
    assert version in doc.splitlines()[0] or version in doc.splitlines()[2], file
    for link in re.findall(r'\]\(([^)]+)\)', doc):
        if not link.startswith("https://"):
            assert (ROOT / link).is_file(), link
print("Release metadata, resources and documentation agree:", version)
