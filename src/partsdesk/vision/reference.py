"""Local nearest-neighbour search. Museum examples are visual evidence only, never identifiers."""
from pathlib import Path
from typing import NamedTuple

import numpy as np


class Reference(NamedTuple):
    label: str
    title: str
    record: str


class ReferenceIndex:
    def __init__(self, path: Path) -> None:
        with np.load(path, allow_pickle=False) as data:
            self.views = data["views"].astype(np.float32)
            self.details = data["details"].astype(np.float32)
            self.records = data["records"].tolist()
            self.labels = data["labels"].tolist()
            self.titles = data["titles"].tolist()

    def search(self, view: np.ndarray, detail: np.ndarray) -> Reference | None:
        # Dot products are cosine similarities, not probabilities. Compare both the scene and a tighter view.
        scene = np.einsum("ij,j->i", self.views, view)
        close = np.einsum("ij,j->i", self.details, detail)
        scores = 0.4 * scene + 0.6 * close
        return self.choose(scores, close)

    def choose(self, scores: np.ndarray, close: np.ndarray) -> Reference | None:
        # The same object can have many views. It gets only one vote.
        order = np.argsort(-scores)
        first = order[0]
        label = self.labels[first]
        score = scores[first]
        if score < 0.80 or close[first] < 0.72:
            return None
        distinct = {}
        for i in order:
            distinct.setdefault(self.records[i], i)
            if len(distinct) == 4:
                break
        votes = sum(self.labels[i] == label for i in distinct.values())
        # Single-example classes need a clear lead. Avoid guessing when a similar housing has a different use.
        other = next((scores[i] for i in order if self.labels[i] != label), 0)
        if score - other < 0.012 and votes < 3:
            return None
        if votes < 2 and (score < 0.86 or score - other < 0.025):
            return None
        if label == "instrument" and (score < 0.85 or (votes < 3 and score - other < 0.02)):
            return None
        return Reference(label, self.titles[first], self.records[first])
