"""deploy/hf_space.py uploads only the website, from the last commit, on the port the image listens on."""
from __future__ import annotations

import gzip
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "deploy"))

import hf_space
import hf_static
import pytest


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


def test_the_static_space_gets_gzipped_copies_and_keeps_the_plain_files(tmp_path: Path) -> None:
    (tmp_path / "data/series").mkdir(parents=True)
    (tmp_path / "data/crops").mkdir()
    page = '{"markets": []}'
    for name in ("index", "crops/tomato", "series/mh-lasalgaon"):
        (tmp_path / f"data/{name}.json").write_text(page, encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/index-a1.js").write_text("import(`./How-b2.js`);s(import.meta.url)", encoding="utf-8")
    (tmp_path / "index.html").write_text('<html><head><meta charset="UTF-8" /><script type="module" crossorigin src="/assets/index-a1.js"></script></head></html>', encoding="utf-8")
    assert hf_static.pack(tmp_path) == 3
    once = (tmp_path / "index.html").read_text(encoding="utf-8")
    hf_static.pack(tmp_path)
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == once, "packing twice changes nothing"
    assert gzip.decompress((tmp_path / "assets/index-a1.jsz").read_bytes()).decode() == "import(`@assets/How-b2.js`);s((location.origin+'/assets/index-a1.js'))"
    for name in ("index", "crops/tomato"):
        assert gzip.decompress((tmp_path / f"data/{name}.jsonz").read_bytes()).decode() == (tmp_path / f"data/{name}.json").read_text(encoding="utf-8") == page
    assert not (tmp_path / "data/series/mh-lasalgaon.jsonz").exists()
    assert once.count('name="packed"') == 1
    assert once.index("<meta charset") < once.index("<script>"), "a browser looks for the charset in the first 1,024 bytes only"


@pytest.mark.parametrize("code", ["import{a}from'./other.js';a()", "import.meta.env.MODE.toString().length"])
def test_code_that_would_break_when_unpacked_stops_the_upload(code: str) -> None:
    with pytest.raises(SystemExit):
        hf_static.pack_code(code + " " * 30, "/assets/index-a1.js")
