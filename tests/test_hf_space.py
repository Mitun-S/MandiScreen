"""deploy/hf_space.py uploads only the website, from the last commit, on the port the image listens on."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "deploy"))

import hf_space


def test_space_gets_only_the_website(tmp_path: Path) -> None:
    files = hf_space.build_folder(tmp_path)
    tops = {f.split("/")[0] for f in files}
    assert tops == {".dockerignore", "Dockerfile", "README.md", "artifacts", "data", "pipeline", "requirements-site.txt",
                    "requirements-v3.txt", "server", "web"}
    assert {f for f in files if f.startswith("pipeline/")} == set(hf_space.PIPELINE), "only what the server imports, no training code"
    assert all(f.startswith("data/model/") for f in files if f.startswith("data/")), "the saved models, no raw data"


def test_the_image_gets_every_pipeline_file_the_server_imports() -> None:
    """Follow the imports from server/ through pipeline/, leaving out those made only while training or for type checks."""
    docker = (ROOT / "deploy/site.Dockerfile").read_text(encoding="utf-8")
    code = "import sys; import server.site, server.report; print(*sorted(m for m in sys.modules if hasattr(sys.modules[m], '__file__') and 'pipeline' in str(sys.modules[m].__file__)))"
    loaded = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert loaded and {f"pipeline/{m}.py" for m in loaded} <= set(hf_space.PIPELINE)
    assert all(f in docker for f in hf_space.PIPELINE)


def test_the_space_folder_has_no_secrets(tmp_path: Path) -> None:
    files = hf_space.build_folder(tmp_path)
    assert not any(f.endswith(".env") or "/.env" in f or f.startswith("web/functions/") for f in files)


def test_space_port_and_user_match_the_image(tmp_path: Path) -> None:
    hf_space.build_folder(tmp_path)
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    docker = (tmp_path / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^sdk: docker$", readme, re.M)
    port = re.search(r"^app_port: (\d+)$", readme, re.M)
    assert port and f"PORT={port.group(1)}" in docker
    assert "--uid 1000 " in docker and "USER site" in docker, "Hugging Face runs Docker Spaces as user 1000"
    short = re.search(r"^short_description: (.*)$", readme, re.M)
    assert short and len(short.group(1)) <= 60, "Hugging Face limits short_description to 60 characters"
