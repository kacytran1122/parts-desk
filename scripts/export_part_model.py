# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "ultralytics==8.4.254",
#   "torch==2.16.0",
#   "torchvision==0.29.2",
#   "onnx==1.24.0",
#   "onnxslim==0.1.101",
#   "onnxruntime==1.32.0",
# ]
#
# [tool.uv.sources]
# torch = { index = "pytorch-cpu", marker = "sys_platform == 'linux'" }
# torchvision = { index = "pytorch-cpu", marker = "sys_platform == 'linux'" }
#
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# ///
"""Export YOLOE-26 with our prompts to one ONNX file, so the app needs neither PyTorch nor Ultralytics.

    uv run --locked --script scripts/export_part_model.py data/part-model.onnx

The weights are downloaded once (30 MB) and checked against a fixed SHA-256. They are licensed
under AGPL-3.0, and so is the exported file.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import runpy
import shutil
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROMPTS_FILE = Path(__file__).with_name("part_prompts.npz")
ASSETS = "https://github.com/ultralytics/assets/releases/download/v8.4.0"
WEIGHTS = "yoloe-26s-seg.pt"
WEIGHTS_SHA256 = "48f24206bc8680d60cbbfa296b0140da849669b9515058b72f5a945142df0654"
OPSET = 17


def prompts() -> list[str]:
    """The names the app expects, read without installing the app."""
    defined = runpy.run_path(str(ROOT / "src/partsdesk/vision/prompts.py"))
    return [*defined["PART_NAMES"], *defined["PLATE_NAMES"]]


def fetch(url: str, sha256: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as response, target.open("wb") as file:  # noqa: S310 - fixed https URL
        shutil.copyfileobj(response, file)
    if hashlib.sha256(target.read_bytes()).hexdigest() != sha256:
        raise SystemExit(f"{target.name} is not the file this script was written for. Nothing was exported.")


def load_yoloe(work: Path):  # noqa: ANN201 - Ultralytics is only imported here
    os.environ.update(YOLO_CONFIG_DIR=str(work), YOLO_AUTOINSTALL="false")
    from ultralytics import YOLOE, settings

    settings.update({"sync": False})  # no usage reports
    return YOLOE(work / WEIGHTS)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export the part model for Parts Desk.")
    parser.add_argument("output", type=Path, help="where to write the ONNX file")
    output = parser.parse_args().output.resolve()
    with np.load(PROMPTS_FILE) as saved:
        names, vectors = [str(name) for name in saved["names"]], saved["vectors"]
    if names != prompts():
        raise SystemExit("The prompts have changed. Run scripts/encode_part_prompts.py first.")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        fetch(f"{ASSETS}/{WEIGHTS}", WEIGHTS_SHA256, work / WEIGHTS)
        model = load_yoloe(work)
        import torch

        model.set_classes(names, torch.from_numpy(vectors))
        exported = model.export(format="onnx", imgsz=640, opset=OPSET, simplify=True, device="cpu")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(exported, output)
    print(f"Exported the part model to {output}")


if __name__ == "__main__":
    main()
