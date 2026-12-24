"""Takes the place of Boxer's run_boxer.py in tests. It keeps what it was given and gives a prepared answer."""
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

arguments = sys.argv[1:]
scene, out = (Path(arguments[arguments.index(name) + 1]) for name in ("--input", "--output_dir"))
shutil.copytree(scene, "seen/scene")
shutil.copytree(out / scene.name, "seen/out")
Path("seen/call.json").write_text(json.dumps({"arguments": arguments, "environment": dict(os.environ)}))
importlib.import_module("behavior")  # some tests let it fail or hang
shutil.copy("answer.csv", out / scene.name / "boxer_3dbbs.csv")
