"""U2-Net foreground and zero-shot CLIP hints for photos without a training tag."""

from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from partsdesk.agents.visual import VisualPlanner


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


def _specimen(frame: np.ndarray) -> np.ndarray | None:
    """In a hot gas test, look for a tall test piece across the plume, away from the glowing rig."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hue, sat, value = cv2.split(hsv)
    red = (hue < 16) & (sat > 170) & (value > 160)
    blue = (hue > 100) & (hue < 135) & (sat > 110) & (value > 100)
    if red.mean() < 0.04 or blue.mean() < 0.005:
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mask = cv2.morphologyEx((gray > 42).astype(np.uint8), cv2.MORPH_OPEN, np.ones((151, 11), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 2.5 < h / w < 8 and cv2.contourArea(contour) > 0.75 * w * h:
            hot = np.nonzero(red[y : y + h])[1]
            plume = np.nonzero(blue[y : y + h])[1]
            if hot.size and plume.size and abs(hot.mean() - x - w / 2) > w and abs(plume.mean() - x - w / 2) < 2 * w:
                return contour[:, 0]
    return None


def _rim(photo: np.ndarray, edge: np.ndarray) -> np.ndarray:
    """Expand a round hub only if an independently detected rim shares its center."""
    h, w = photo.shape[:2]
    scale = 480 / max(h, w)
    contour = (edge * scale).astype(np.float32)
    (x, y), r = cv2.minEnclosingCircle(contour)
    if not 45 < r < 135 or cv2.contourArea(contour) < 0.50 * np.pi * r**2:
        return edge
    gray = cv2.cvtColor(cv2.resize(photo, (round(w * scale), round(h * scale))), cv2.COLOR_BGR2GRAY)
    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        1.3,
        24,
        param1=130,
        param2=50,
        minRadius=round(r),
        maxRadius=round(min(r * 2.1, min(gray.shape) / 2)),
    )
    if circles is not None:
        for cx, cy, radius in circles[0]:
            if np.hypot(cx - x, cy - y) < r * 0.30 and r * 1.22 < radius <= min(
                cx, cy, gray.shape[1] - cx, gray.shape[0] - cy
            ):
                angle = np.linspace(0, np.pi * 2, 128, endpoint=False)
                return (np.column_stack((np.cos(angle), np.sin(angle))) * radius + (cx, cy)) / scale
    return edge


class Foreground:
    def __init__(self, folder: Path, *, building: bool = False) -> None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.segment = ort.InferenceSession(str(folder / "u2.onnx"), options, providers=["CPUExecutionProvider"])
        self.clip = ort.InferenceSession(str(folder / "vision.onnx"), options, providers=["CPUExecutionProvider"])
        tap = "/vision_model/encoder/layers.7/Add_1_output_0"
        self.outputs = ["image_embeds"] + ([tap] if tap in {v.name for v in self.clip.get_outputs()} else [])
        self.index = None if building else VisualPlanner(Path(__file__).parent)
        with np.load(Path(__file__).with_name("families.npz")) as data:
            self.names, self.vectors = data["names"], data["vectors"]

    @staticmethod
    def detail(photo: np.ndarray, edge: np.ndarray) -> np.ndarray:
        """Enlarge the subject with a little context, without drawing an outline on the pixels."""
        lo, hi = edge.min(axis=0), edge.max(axis=0)
        margin = max(hi - lo) * 0.10 + 1
        x, y = np.maximum(0, lo - margin).astype(int)
        right, bottom = (hi + margin).astype(int)
        return photo[y:bottom, x:right]

    def embed(self, photo: np.ndarray) -> np.ndarray:
        return self.encode(photo)[0]

    def encode(self, photo: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        pixels = _input(photo, 224, (0.48145, 0.45783, 0.40821), (0.26863, 0.2613, 0.27578))
        vector, *hidden = self.clip.run(self.outputs, {"pixel_values": pixels})
        vector = vector[0]
        return vector / max(np.linalg.norm(vector), 1e-8), hidden[0] if hidden else None

    def find(self, photo: np.ndarray) -> tuple[np.ndarray, str | None, tuple[np.ndarray, np.ndarray | None]] | None:
        h, w = photo.shape[:2]
        frame = cv2.resize(photo, (320, 320), interpolation=cv2.INTER_AREA)
        specimen = _specimen(frame)
        if specimen is not None:
            return specimen * (w / 320, h / 320), "test specimen", self.encode(photo)

        features = self.encode(photo)
        family = _family(self.names, self.vectors @ features[0])
        engine = family == "aircraft engine or component"
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        # Change the view before inference so a bench or rail is less likely to join a long engine.
        sideways = engine and w > h and frame.std(axis=2).mean() < 2 and (gray < 25).mean() < 0.2
        if sideways:
            frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        elif engine and (gray < 25).mean() > 0.35:
            frame = cv2.cvtColor(cv2.equalizeHist(gray), cv2.COLOR_GRAY2BGR)
        inputs = _input(frame, 320, (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
        mask = self.segment.run(["1959"], {"input.1": inputs})[0][0, 0]
        if sideways:
            mask = cv2.rotate(mask, cv2.ROTATE_90_COUNTERCLOCKWISE)
            # Disconnect narrow bridges to nearby people and stands in high-contrast scenes.
            if (mask > 0.99).mean() > 0.12:
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (49, 49))
                mask = cv2.morphologyEx((mask > 0.90).astype(np.uint8), cv2.MORPH_OPEN, kernel)
            else:
                mask = (mask > 0.56).astype(np.uint8)
        edge = _edge(mask, w, h)
        if edge is None:
            return None
        if engine:
            rim = _rim(photo, edge)
            if rim is not edge:
                return rim, "rotor", features
        return edge, family, features
