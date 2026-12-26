"""Build transformer training inputs from a JSON manifest and local files named <sha256>.jpg."""

import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from partsdesk.vision.foreground import _input
from partsdesk.vision.images import decode_image


def cache(model, manifest, images, output):
    rows = json.loads(Path(manifest).read_text())
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    runner = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])
    tokens = np.lib.format.open_memmap(
        Path(output).with_suffix(".npy"), mode="w+", dtype="float16", shape=(len(rows), 50, 768)
    )
    for index, row in enumerate(rows):
        path = Path(images) / (row["sha256"] + ".jpg")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Unexpected input at row {index}")
        photo = decode_image(data) if "case" in row else cv2.imdecode(np.frombuffer(data, np.uint8), 1)
        pixels = _input(photo, 224, (0.48145, 0.45783, 0.40821), (0.26863, 0.2613, 0.27578))
        tokens[index] = runner.run(["/vision_model/encoder/layers.10/Add_1_output_0"], {"pixel_values": pixels})[0][0]
    tokens.flush()
    np.savez(output, labels=[r["label"] for r in rows], review=["case" in r for r in rows])


if __name__ == "__main__":
    cache(*sys.argv[1:])
