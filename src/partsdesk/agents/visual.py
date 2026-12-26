"""Independent family and retrieval evidence, reconciled by a skeptical reviewer before catalog lookup."""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from partsdesk.agents.finding import Agent, AgentFinding, Subject


@dataclass(frozen=True)
class Vote:
    family: str
    strength: float
    margin: float


@dataclass(frozen=True)
class Review:
    family: str | None
    findings: tuple[AgentFinding, ...]


class FamilyAgent:
    """Frozen CLIP followed by a GPU-trained shared layer and two classification heads."""

    def __init__(self, path: Path):
        with np.load(path, allow_pickle=False) as model:
            self.center, self.hidden, self.bias = model["center"], model["hidden"], model["bias"]
            self.output, self.offset = model["output"], model["offset"]
            self.focus, self.classes = model["focus"], model["classes"].tolist()

    def predict(self, scene: np.ndarray, detail: np.ndarray) -> Vote:
        features = .78 * scene + .22 * detail - self.center
        features *= 15 / max(np.linalg.norm(features), 1e-5)
        hidden = np.maximum(0, np.einsum("ij,j->i", self.hidden, features) + self.bias)
        logits = np.einsum("ij,j->i", self.output, hidden) + self.offset
        scores, mechanical = np.split(logits, [len(self.classes)])
        # The last output represents everything outside the specialist's families.
        # Rerank mechanical alternatives only when the expert also recognizes the group.
        if mechanical.argmax() != len(mechanical) - 1:
            scores[self.focus] += .4 * (mechanical[:-1] - mechanical[-1])
        weights = np.exp((scores - scores.max()) / 1.5)
        scores = weights / weights.sum()
        top, second = scores.argsort()[-2:][::-1]
        return Vote(self.classes[top], float(scores[top]), float(scores[top] - scores[second]))


class TunedEncoder:
    """Complete the final three attention and feed-forward blocks on the scene's image tokens."""

    def __init__(self, folder: Path):
        self.classes = json.loads((folder / "encoder.json").read_text(encoding="utf-8"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.model = ort.InferenceSession(str(folder / "encoder.onnx"), options, providers=["CPUExecutionProvider"])

    def predict(self, tokens: np.ndarray) -> Vote:
        logits = self.model.run(["logits"], {"tokens": tokens})[0][0]
        weights = np.exp((logits - logits.max()) / 1.35)
        scores = weights / weights.sum()
        first, second = scores.argsort()[-2:][::-1]
        return Vote(self.classes[first], float(scores[first]), float(scores[first] - scores[second]))


class GalleryAgent:
    """Search the reference photos. A part listed with many views gets only one vote."""

    def __init__(self, model: np.lib.npyio.NpzFile, records: list[str]):
        self.views = model["views"].astype(np.float32)
        self.labels = model["classes"][model["targets"]].tolist()
        self.records = records
        if not len(self.views) == len(records) == len(self.labels):
            raise ValueError("Catalog vectors and source records must align")

    def search(self, vector: np.ndarray) -> tuple[Vote, dict[str, tuple[float, str]]]:
        scores = np.einsum("ij,j->i", self.views, vector)
        seen = set()
        best = {}
        votes = Counter()
        for i in np.argsort(-scores):
            record, family = self.records[i], self.labels[i]
            if record in seen:
                continue
            seen.add(record)
            best.setdefault(family, (float(scores[i]), record))
            if len(seen) <= 7:
                votes[family] += 1
            if len(seen) >= 40:
                break
        first = votes.most_common(1)[0][0]
        return Vote(first, best[first][0], votes[first]), best


def reconcile(model: Vote, nearby: Vote, detail: Vote | None) -> str | None:
    """Request independent support for weak scores. A disagreement can end in a retake."""
    if model.strength >= .58 and model.margin >= .2:
        return model.family
    if nearby.family == model.family and nearby.strength >= .71 and model.strength >= .35:
        return model.family
    if detail and detail.family == model.family and model.strength >= .38 and model.margin >= .09:
        return model.family
    if nearby.strength >= .86 and nearby.margin >= 4 and detail and detail.family == nearby.family:
        return nearby.family
    return None


class CatalogAgent:
    """Fetch fields only from the chosen record. No data from this agent can populate identifiers."""

    def __init__(self, entries: dict):
        self.entries = entries

    def lookup(self, record: str) -> AgentFinding:
        row = self.entries[record]
        fields = tuple(f"{key}\t{value}" for key, value in row["fields"].items())
        return AgentFinding(Agent.CATALOG, Subject.EXAMPLE, "Specifications belong to the comparison item only.",
                            "Catalog record", row["title"], text=(record, *fields))


class VisualPlanner:
    def __init__(self, folder: Path):
        catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
        with np.load(folder / "catalog.npz", allow_pickle=False) as model:
            self.gallery = GalleryAgent(model, catalog["records"])
        self.classifier = FamilyAgent(folder / "mechanical.npz")
        self.encoder = TunedEncoder(folder)
        self.catalog = CatalogAgent(catalog["entries"])

    def review(self, scene: np.ndarray, detail: np.ndarray, tokens: np.ndarray | None = None) -> Review:
        model = self.classifier.predict(scene, detail)
        nearby, best = self.gallery.search(scene)
        tuned = self.encoder.predict(tokens) if tokens is not None else None
        source = "CLIP + mechanical expert"
        if tuned:
            # Prefer the adapted encoder on decisive margins. Keep crop evidence for close calls.
            if tuned.strength >= .48 and tuned.margin >= .16 or tuned.family == nearby.family and tuned.strength >= .35:
                model = tuned
                source = "Three-block CLIP encoder"
            elif tuned.family == model.family and tuned.strength >= .25:
                model = Vote(model.family, max(model.strength, tuned.strength), max(model.margin, tuned.margin))
                source = "Three-block CLIP + mechanical expert"
        evidence = [
            AgentFinding(Agent.FAMILY, Subject.FAMILY, "Proposed family from the image.",
                         source, model.family, confidence=model.strength),
            AgentFinding(Agent.GALLERY, Subject.NEIGHBORS, "Most common family among seven distinct catalog items.",
                         "CLIP similarity", nearby.family),
        ]
        retry = None
        if model.family != nearby.family or model.margin < .2:
            retry, close = self.gallery.search(detail)
            evidence.append(AgentFinding(Agent.GALLERY, Subject.DETAIL, "Second search using the isolated part.",
                                         "CLIP crop similarity", retry.family))
            for family, hit in close.items():
                if family not in best or hit[0] > best[family][0]:
                    best[family] = hit
        chosen = reconcile(model, nearby, retry)
        # A classifier always ranks something first, even far outside its training domain.
        if max((score for score, _ in best.values()), default=0.) < .67:
            chosen = None
        if chosen and chosen in best and best[chosen][0] >= .73:
            evidence.append(self.catalog.lookup(best[chosen][1]))
        if not chosen:
            action = "Try a closer side view with the markings in focus."
        elif model.family != nearby.family:
            action = "The model and catalog disagree. Check the markings before relying on this suggestion."
        else:
            action = "Compare the nameplate or add a tag to check identity."
        evidence.append(AgentFinding(Agent.VISUAL_REVIEW, Subject.VISUAL_REVIEW, action, "Visual review", chosen))
        return Review(chosen, tuple(evidence))
