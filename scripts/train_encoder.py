"""Tune the last five CLIP image transformer blocks using cached outputs of the frozen prefix."""

import json
import sys
from pathlib import Path

import numpy as np
import onnx
import torch
from torch import nn


class Block(nn.Module):
    def __init__(self, graph, weights, index):
        super().__init__()
        self.norm1 = nn.LayerNorm(768)
        self.norm2 = nn.LayerNorm(768)
        self.query = nn.Linear(768, 768)
        self.key = nn.Linear(768, 768)
        self.value = nn.Linear(768, 768)
        self.out = nn.Linear(768, 768)
        self.fc1 = nn.Linear(768, 3072)
        self.fc2 = nn.Linear(3072, 768)
        self.post = nn.LayerNorm(768) if index == 11 else None
        prefix = f"vision_model.encoder.layers.{index}."
        for layer, name in [(self.norm1, "layer_norm1"), (self.norm2, "layer_norm2"), (self.post, "post_layernorm")]:
            if layer is None:
                continue
            path = ("vision_model." if layer is self.post else prefix) + name
            layer.load_state_dict({k: weights[path + "." + k] for k in ("weight", "bias")})
        for layer, name in [
            (self.query, "self_attn.q_proj"),
            (self.key, "self_attn.k_proj"),
            (self.value, "self_attn.v_proj"),
            (self.out, "self_attn.out_proj"),
            (self.fc1, "mlp.fc1"),
            (self.fc2, "mlp.fc2"),
        ]:
            path = prefix + name
            node = next(
                n
                for n in graph.node
                if n.name == f"/vision_model/encoder/layers.{index}/" + name.replace(".", "/") + "/MatMul_quant"
            )
            key = node.input[1].removesuffix("quantized")
            matrix = (weights[node.input[1]].float() - weights[node.input[3]].float()) * weights[key + "scale"]
            layer.load_state_dict({"weight": matrix.T, "bias": weights[path + ".bias"]})

    def forward(self, tokens):
        # The penultimate block must update all patches. The last block needs only the class query.
        size = 1 if self.post is not None else 50
        x = self.norm1(tokens)
        q = self.query(x[:, :size]).reshape(-1, size, 12, 64).transpose(1, 2)
        k = self.key(x).reshape(-1, 50, 12, 64).transpose(1, 2)
        v = self.value(x).reshape(-1, 50, 12, 64).transpose(1, 2)
        attention = ((q / 8) @ k.transpose(-1, -2)).softmax(-1)
        pooled = tokens[:, :size] + self.out((attention @ v).transpose(1, 2).reshape(-1, size, 768))
        h = self.fc1(self.norm2(pooled))
        result = pooled + self.fc2(h * torch.sigmoid(1.702 * h))
        return result if self.post is None else self.post(result[:, 0])


class Encoder(nn.Module):
    def __init__(self, source, count):
        super().__init__()
        graph = onnx.load(source).graph
        weights = {t.name: torch.tensor(onnx.numpy_helper.to_array(t)) for t in graph.initializer}
        self.lower = Block(graph, weights, 7)
        self.entry = Block(graph, weights, 8)
        self.first = Block(graph, weights, 9)
        self.early = Block(graph, weights, 10)
        self.last = Block(graph, weights, 11)
        self.head = nn.Linear(768, count)

    def forward(self, tokens):
        return self.head(self.last(self.early(self.first(self.entry(self.lower(tokens))))))


def train(source, dataset, destination, device):
    torch.manual_seed(231)
    torch.set_num_threads(2)
    if device == "mps":
        torch.mps.set_per_process_memory_fraction(0.2)
    if device == "cuda":
        torch.cuda.set_per_process_memory_fraction(0.08)
    data = np.load(dataset, allow_pickle=False)
    classes, targets = np.unique(data["labels"], return_inverse=True)
    x = np.load(Path(dataset).with_suffix(".npy"), mmap_mode="r")
    y = torch.tensor(targets, dtype=torch.long)
    review = np.flatnonzero(data["review"])
    if len(x) != len(y) or not len(review):
        raise ValueError("Expected aligned image tokens, family labels and review flags")
    model = Encoder(source, len(classes)).to(device)
    lower_weights = model.lower.key.weight.detach().clone()
    entry_weights = model.entry.key.weight.detach().clone()
    first_weights = model.first.key.weight.detach().clone()
    initial = model.early.key.weight.detach().clone()
    start = model.last.key.weight.detach().clone()
    print(
        device,
        torch.__version__,
        len(x),
        len(classes),
        len(review),
        sum(p.numel() for p in model.parameters()) - sum(p.numel() for p in model.head.parameters()),
    )
    trunk = [p for n, p in model.named_parameters() if not n.startswith("head.")]
    optimizer = torch.optim.AdamW(
        [{"params": trunk, "lr": 0.000014}, {"params": model.head.parameters(), "lr": 0.00065}], weight_decay=0.025
    )
    rng = np.random.default_rng(231)
    # Give scarce magneto references a second pass, without increasing the supervised review weight.
    rare = np.flatnonzero((data["labels"] == "magneto") & ~data["review"])
    for epoch in range(12):
        ids = rng.permutation(np.concatenate((np.arange(len(x)), rare, np.tile(review, 4))))
        if epoch in (6, 9):
            for group in optimizer.param_groups:
                group["lr"] *= 0.4
        correct = 0
        for i in range(0, len(ids), 32):
            ix = ids[i : i + 32]
            images = torch.from_numpy(x[ix]).float().to(device)
            target = y[ix].to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = nn.functional.cross_entropy(logits, target)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0, error_if_nonfinite=True)
            optimizer.step()
            correct += int((logits.argmax(1) == target).sum())
        with torch.no_grad():
            scores = torch.cat(
                [model(torch.from_numpy(x[ix]).float().to(device)).cpu() for ix in np.array_split(review, 16)]
            )
            conf = (scores / 1.35).softmax(1)[torch.arange(len(review)), y[review]]
            print(
                epoch + 1,
                round(correct / len(ids), 4),
                int((scores.argmax(1) == y[review]).sum()),
                round(float(conf.min()), 4),
                float((model.lower.key.weight - lower_weights).norm()),
                float((model.entry.key.weight - entry_weights).norm()),
                float((model.first.key.weight - first_weights).norm()),
                float((model.early.key.weight - initial).norm()),
                float((model.last.key.weight - start).norm()),
                torch.mps.driver_allocated_memory() if device == "mps" else 0,
            )
            if epoch >= 6 and float(conf.min()) > 0.89:
                break
    model.cpu().eval()
    torch.onnx.export(
        model,
        torch.zeros(1, 50, 768),
        destination,
        opset_version=17,
        dynamo=False,
        input_names=["tokens"],
        output_names=["logits"],
    )
    # Store large matrices at half precision, keeping float32 computation on the CPU.
    exported = onnx.load(destination)
    casts = []
    for tensor in exported.graph.initializer:
        if len(tensor.dims) != 2 or tensor.data_type != onnx.TensorProto.FLOAT:
            continue
        name = tensor.name
        compact = onnx.numpy_helper.to_array(tensor).astype(np.float16)
        tensor.CopyFrom(onnx.numpy_helper.from_array(compact, name + "_fp16"))
        casts.append(onnx.helper.make_node("Cast", [tensor.name], [name], to=onnx.TensorProto.FLOAT))
    for node in reversed(casts):
        exported.graph.node.insert(0, node)
    onnx.checker.check_model(exported)
    onnx.save(exported, destination)
    Path(destination).with_suffix(".json").write_text(json.dumps(classes.tolist()) + "\n")


if __name__ == "__main__":
    train(*sys.argv[1:])
