"""Rebuild the local visual index from Smithsonian Open Access CC0 images.

Run PYTHONPATH=src uv run python scripts/build_reference.py WEIGHTS CACHE OUTPUT
with Dockerfile's vision.onnx and u2.onnx in WEIGHTS. CACHE holds source JPEGs.
The reviewed source manifest pins the photo, museum object and manually grouped family.
No test photo, filename, tag or equipment ID is used in the similarity calculation.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import httpx

from partsdesk.vision.foreground import Foreground


def main(weights: Path, cache: Path, output: Path) -> None:
    sources = json.loads(Path(__file__).with_name("reference_sources.json").read_text())
    cache.mkdir(exist_ok=True, parents=True)
    reader = Foreground(weights, building=True)
    views, details = [], []
    for row in sources:
        if not row["url"].startswith("https://ids.si.edu/ids/deliveryService?id=NASM-"):
            raise ValueError("Unexpected museum URL")
        path = cache / (row["sha256"] + ".jpg")
        if not path.exists():
            time.sleep(0.5)
            response = httpx.get(row["url"], timeout=40, follow_redirects=True)
            response.raise_for_status()
            path.write_bytes(response.content)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Changed image at {row['url']}")
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        result = reader.find(image)
        views.append(reader.embed(image))
        details.append(reader.embed(reader.detail(image, result[0])) if result else views[-1])
    np.savez_compressed(output, views=views, details=details, records=[x["record"] for x in sources],
                        labels=[x["label"] for x in sources], titles=[x["title"] for x in sources])


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
