"""Local OCR for one image (rapidocr + onnxruntime on CPU, models bundled with the package). Zero AI spend, no network.
Usage: <ocr venv python> scripts/ocr_image.py <image>  -> JSON {"lines": [...]} on stdout."""
import json, sys
from rapidocr_onnxruntime import RapidOCR
res, _ = RapidOCR()(sys.argv[1])
print(json.dumps({"lines": [r[1] for r in (res or []) if r and float(r[2]) >= 0.5]}))
