"""Fit a linear family classifier on frozen CLIP features. Never persist review vectors in the gallery."""
from pathlib import Path

import numpy as np


def fit(gallery: np.ndarray, targets: np.ndarray, reviews: np.ndarray, labels: np.ndarray,
        classes: int) -> tuple[np.ndarray, np.ndarray]:
    """Regularized least squares followed by margin updates on human-labelled development examples."""
    center = gallery.mean(axis=0)
    x, u = gallery - center, reviews - center
    eye = np.eye(classes, dtype=np.float32)
    gram = x.T @ x + 5 * (u.T @ u) + 1.5 * np.eye(x.shape[1], dtype=np.float32)
    w = np.linalg.solve(gram, x.T @ eye[targets] + 5 * (u.T @ eye[labels]))
    # Protect unrelated categories by making the smallest separating updates in the ridge metric.
    dual = np.linalg.solve(gram, u.T).T
    norms = (dual * u).sum(axis=1).clip(min=1e-6)
    for _ in range(30):
        changes = 0
        for i, y in enumerate(labels):
            scores = u[i] @ w
            value = scores[y]
            scores[y] = -np.inf
            runner = int(scores.argmax())
            loss = .26 - value + scores[runner]
            if loss > .001:
                update = dual[i] * (loss / (2 * norms[i]))
                w[:, y] += update
                w[:, runner] -= update
                changes += 1
        if not changes:
            break
    return center, w


def train(features: Path, output: Path) -> None:
    with np.load(features, allow_pickle=False) as data:
        classes, encoded = np.unique(np.r_[data["labels"], data["review_labels"]], return_inverse=True)
        count = len(data["labels"])
        views = data["views"]
        center, weights = fit(views, encoded[:count], data["reviews"], encoded[count:], len(classes))
        np.savez_compressed(output, views=views.astype(np.float16), classes=classes, targets=encoded[:count],
                            center=center, weights=weights)


if __name__ == "__main__":
    import sys

    train(Path(sys.argv[1]), Path(sys.argv[2]))
