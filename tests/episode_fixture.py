"""Two genuine DIRECT freezes, with only the authoring process simulated."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import direct_pipeline as direct
import direct_runtime as runtime

ROOT = Path(__file__).resolve().parents[1]


def register(root, revision="E99-R1", transform=None):
    source = ROOT / "examples/E01-01"
    paths = []
    for clip in ("E99-01", "E99-02"):
        data = direct.load(source / "manifest.json")
        text = (source / data["final"]).read_text(encoding="utf-8")
        data.update(clip_id=clip, revision=revision, final=f"{clip}-{revision}.txt")
        for item in data["source_files"]:
            item["path"] = str(source / item["path"])
        if transform:
            transform(data)
        path = root / f"{clip}-{revision}.json"
        direct.write(path, data)
        paths.append(path)
    registry = root / f"{revision}.sqlite"
    direct.dispatch(SimpleNamespace(action="register", registry=registry, group="test",
                                    episode_complete=True, manifests=paths))
    return [SimpleNamespace(registry=registry, clip=direct.load(p)["clip_id"], revision=revision,
                            parallel=2, timeout=1, codex="unused") for p in paths], text


def author(text):
    def launch(codex, role, packet, directory, timeout, **kwargs):
        authored = json.dumps(dict(execution_prompt=text, postproduction_notes=""))
        return authored, {"context_id": directory.name}, directory / "mock"
    return patch.object(runtime, "launch", side_effect=launch)
