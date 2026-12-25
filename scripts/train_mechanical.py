"""Train the shared and mechanical classifiers from normalized frozen image embeddings.

Use PyTorch for training only. Export plain arrays for CPU inference.
"""

import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

SPECIALISTS = set(
    [
        "actuator",
        "magneto",
        "wheel",
        "valve",
        "transmitter",
        "generator",
        "light",
        "switch",
        "bracket",
        "pump",
        "motor",
        "cylinder",
        "filter",
        "hose",
        "pulley",
        "starter",
        "strut",
        "brake",
        "bellcrank",
        "carburetor",
        "bearing",
        "piston",
        "sensor",
        "gear",
        "shaft",
        "bushing",
        "hinge",
        "spring",
        "rod",
    ]
)


def fit(x, y, reviewed, target, classes, device, seed=371):
    torch.manual_seed(seed)
    focus = np.isin(classes, list(SPECIALISTS))
    # The two heads see the same paired representation but specialize through separate losses.
    center = x.mean(0)

    def normalize(a):
        z = a - center
        return z * (15 / np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-5))

    features = torch.tensor(normalize(np.concatenate([x, reviewed])), device=device)
    labels = torch.tensor(np.r_[y, target], dtype=torch.long, device=device)
    mapping = np.full(len(classes), int(focus.sum()), dtype=np.int64)
    mapping[focus] = np.arange(focus.sum())
    mechanical = torch.tensor(mapping[np.r_[y, target]], dtype=torch.long, device=device)
    weights = ((np.bincount(y, minlength=len(classes)) + 15) / 100) ** -0.33
    importance = np.where(np.isin(y, np.flatnonzero(focus)), 1.45, 1.0)
    weights = torch.tensor(
        np.r_[weights[y] * importance, np.full(len(target), 4.0)], dtype=torch.float32, device=device
    )
    model = nn.Sequential(
        nn.Dropout(0.10),
        nn.Linear(512, 384),
        nn.ReLU(),
        nn.Dropout(0.2),
        nn.Linear(384, len(classes) + focus.sum() + 1),
    ).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0025, weight_decay=0.02)
    rng = np.random.default_rng(seed)
    loss_fn = nn.CrossEntropyLoss(reduction="none")
    start = time.monotonic()
    for epoch in range(36):
        model.train()
        for batch in np.array_split(rng.permutation(len(labels)), 24):
            idx = torch.tensor(batch, device=device)
            logits = model(features[idx])
            main, expert = logits[:, : len(classes)], logits[:, len(classes) :]
            losses = loss_fn(main, labels[idx]) + 0.6 * loss_fn(expert, mechanical[idx])
            loss = (losses * weights[idx]).mean()
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
        if epoch in (14, 24, 35):
            model.eval()
            with torch.no_grad():
                logits = model(features[len(y) :])[:, : len(classes)]
                correct = int((logits.argmax(1) == labels[len(y) :]).sum().item())
            print(
                device,
                epoch + 1,
                "epochs",
                correct,
                "/",
                len(target),
                "review families",
                round(time.monotonic() - start, 2),
                "seconds",
                flush=True,
            )
    return dict(
        center=center,
        classes=classes,
        focus=focus,
        hidden=model[1].weight.detach().cpu().numpy(),
        bias=model[1].bias.detach().cpu().numpy(),
        output=model[4].weight.detach().cpu().numpy(),
        offset=model[4].bias.detach().cpu().numpy(),
    )


def train(archive: Path, output: Path, device: str, folds=0):
    with np.load(archive, allow_pickle=False) as data:
        classes, y = np.unique(np.r_[data["labels"], data["review_labels"]], return_inverse=True)
        x, u = data["views"], data["reviews"]
    fold = np.random.default_rng(481).permutation(len(u)) % max(folds, 1)
    print("PyTorch", torch.__version__, device, len(x), len(u), len(classes), flush=True)
    for i in range(max(folds, 1)):
        train = fold != i if folds else np.ones(len(u), dtype=bool)
        weights = fit(x, y[: len(x)], u[train], y[len(x) :][train], classes, device)
        np.savez_compressed(output.with_suffix(f".{i}.npz") if folds else output, **weights)


if __name__ == "__main__":
    train(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 0)
