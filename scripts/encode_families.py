"""Offline prompt export for the foreground classifier. No reference photos are used.

Use tokenizers 0.21.4, numpy and onnxruntime with tokenizer.json and onnx/text_model_quantized.onnx
from Xenova/clip-vit-base-patch32 (6b7c523703ae26e39be4b03774966f8571c7f523) in the working folder.
Copy the resulting families.npz into src/partsdesk/vision. See Dockerfile for image model hashes.
"""
import numpy as np
import onnxruntime as rt
from tokenizers import Tokenizer

tok = Tokenizer.from_file("tokenizer.json")
text = rt.InferenceSession("text_model_quantized.onnx")
labels = {
    "flight instrument": [
        "aircraft cockpit gauge",
        "aircraft altimeter",
        "aircraft tachometer",
        "round analog dial instrument",
    ],
    "aircraft engine": [
        "aircraft piston engine",
        "jet engine",
        "aircraft engine in a test facility",
        "radial aircraft engine",
    ],
    "propeller": ["airplane propeller"],
    "compressor rotor": ["turbine wheel", "compressor rotor blades"],
    "avionics unit": ["aircraft radio receiver", "avionics control box"],
    "instrument panel": ["aircraft instrument panel"],
    "other": [
        "metal object",
        "metal cylinder",
        "machine part",
        "bearing",
        "screw",
        "metal ring",
        "pump",
        "electrical component",
        "test equipment",
        "background",
        "paper document",
        "person",
        "workbench",
        "electrical wire",
        "tools",
    ],
}


def norm(v):
    return v / np.linalg.norm(v)


vec = []
names = []
for k, words in labels.items():
    for w in words:
        names.append(k)
        vec.append(norm(text.run(None, {"input_ids": np.array([tok.encode("a photo of a " + w).ids], np.int64)})[0][0]))
np.savez("families.npz", names=names, vectors=vec)
