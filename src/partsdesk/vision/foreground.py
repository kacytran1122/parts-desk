"""U2-Net foreground and zero-shot CLIP hints for photos without a training tag."""
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort


def _input(photo: np.ndarray, edge: int, mean: tuple, std: tuple) -> np.ndarray:
    rgb = cv2.resize(photo, (edge, edge), interpolation=cv2.INTER_AREA)[:, :, ::-1]
    return ((rgb / 255 - mean) / std).transpose(2, 0, 1)[None].astype(np.float32)


def _family(names: np.ndarray, similarities: np.ndarray) -> str | None:
    # Compare distinct families, including negative prompts. Similarities are not probabilities.
    scores = sorted(((float(similarities[names == name].max()), str(name)) for name in np.unique(names)), reverse=True)
    (score, label), (runner, _) = scores[:2]
    if label == "other" or score < 0.28 or score - runner < 0.008:
        return None
    return "aircraft engine or component" if label == "aircraft engine" else label


def _edge(mask: np.ndarray, width: int, height: int) -> np.ndarray | None:
    binary = (mask > 0.5).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    edge = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(edge) / mask.size
    if not 0.004 < area < 0.94:
        return None
    return edge[:, 0] * (width / mask.shape[1], height / mask.shape[0])


class Foreground:
    def __init__(self, folder: Path) -> None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.segment = ort.InferenceSession(str(folder / "u2.onnx"), options, providers=["CPUExecutionProvider"])
        self.clip = ort.InferenceSession(str(folder / "vision.onnx"), options, providers=["CPUExecutionProvider"])
        with np.load(Path(__file__).with_name("families.npz")) as data:
            self.names, self.vectors = data["names"], data["vectors"]

    def find(self, photo: np.ndarray) -> tuple[np.ndarray, str | None] | None:
        inputs = _input(photo, 320, (.485, .456, .406), (.229, .224, .225))
        mask = self.segment.run(["1959"], {"input.1": inputs})[0][0, 0]
        edge = _edge(mask, photo.shape[1], photo.shape[0])
        if edge is None:
            return None
        pixels = _input(photo, 224, (.48145, .45783, .40821), (.26863, .2613, .27578))
        vector = self.clip.run(["image_embeds"], {"pixel_values": pixels})[0][0]
        return edge, _family(self.names, self.vectors @ (vector / max(np.linalg.norm(vector), 1e-8)))
