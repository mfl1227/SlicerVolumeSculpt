"""Check the public identity, store assets and relative links without network access."""
from pathlib import Path
import re, struct

root = Path(__file__).resolve().parents[1]
meta = dict(re.findall(r'^set\(EXTENSION_(\w+) "([^"]*)"\)', (root / "CMakeLists.txt").read_text(), re.M))
assert meta["CONTRIBUTORS"] == "mfl1227", "Use the public contributor handle"
assert meta["HOMEPAGE"] == "https://github.com/mfl1227/SlicerVolumeSculpt"
assert meta["CATEGORY"] == "Segmentation" and meta["DEPENDS"] == "NA"
assert meta["STATUS"] == "1.1.0-rc.2"
prefix = "https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/"
assert meta["ICONURL"] == prefix + "VolumeSculpt/Resources/Icons/VolumeSculpt.png"
shots = meta["SCREENSHOTURLS"].split()
assert shots == [prefix + "Docs/" + name + ".png" for name in ("HeadSteps", "HeadNotch", "HeadWave", "Remove", "Direct", "Lasso", "Keep", "Segment")]
for url in [meta["ICONURL"], *shots]:
    data = (root / url[len(prefix):]).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    w, h = struct.unpack(">II", data[16:24])
    assert (w == h and w >= 128) if url == meta["ICONURL"] else (w >= 1000 and h >= 600)
    pos = 8
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos+8])
        assert kind not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"), (url, kind)
        pos += size + 12
    assert pos == len(data)
for filename in ("README.md", "README_CN.md"):
    doc = (root / filename).read_text()
    for term in ("mfl1227", "MIT", "CTACardio", "CTChest", "CTBrain", "Docs/HeadSteps.png", "Docs/HeadNotch.png", "Docs/HeadWave.png", "Docs/Direct.png", "Docs/Remove.png", "Docs/Lasso.png", "Docs/Keep.png", "Docs/Segment.png"):
        assert term in doc, (filename, term)
    gallery = list(dict.fromkeys(re.findall(r'!\[[^\]]*\]\((Docs/[^)]+)\)', doc)))
    assert gallery == [url[len(prefix):] for url in shots], (filename, gallery)
    assert "34627-macosx" not in doc
print("Listing checks passed")
