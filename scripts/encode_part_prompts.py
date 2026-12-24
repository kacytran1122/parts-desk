# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "ultralytics==8.4.254",
#   "torch==2.16.0",
#   "torchvision==0.29.2",
#   "clip @ git+https://github.com/ultralytics/CLIP.git@25968bb5a14158f9f76beef10621946a54195a18",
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
"""Turn the detector's prompts into numbers and save them in part_prompts.npz.

Run this only after changing the prompts in src/partsdesk/vision/prompts.py:

    uv run --script scripts/encode_part_prompts.py

It downloads Apple's MobileCLIP2 text encoder (254 MB). Apple licenses those weights for
non-commercial research only. The app, its Docker image and export_part_model.py use the
saved numbers and never need the encoder.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
from export_part_model import ASSETS, PROMPTS_FILE, WEIGHTS, WEIGHTS_SHA256, fetch, load_yoloe, prompts

ENCODER = "mobileclip2_b.ts"
ENCODER_SHA256 = "35d7f213e4d75f38514e4656ad3cb91158bd33e3805d8ac349f23b186f66982f"


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        fetch(f"{ASSETS}/{WEIGHTS}", WEIGHTS_SHA256, work / WEIGHTS)
        fetch(f"{ASSETS}/{ENCODER}", ENCODER_SHA256, work / ENCODER)
        os.chdir(work)  # the encoder is looked up in the current folder
        model, names = load_yoloe(work), prompts()
        vectors = model.get_text_pe(names).cpu().numpy().astype(np.float32)
    np.savez_compressed(PROMPTS_FILE, names=np.array(names), vectors=vectors)
    print(f"Saved {len(names)} prompts to {PROMPTS_FILE}")


if __name__ == "__main__":
    main()
