"""Put the dynamic website (server/site.py + the built app) on a Hugging Face Docker Space. Guide: docs/DEPLOY_HF_SPACE.md.

What goes up is only what the website image needs, taken from the last commit (never uncommitted work):
web/, server/, the seven pipeline files and four saved models the server uses, requirements-site.txt, requirements-v3.txt,
.dockerignore, deploy/site.Dockerfile (as Dockerfile) and a Space README. Not the training code, raw data, or .env.
Hugging Face builds the image.

The token is read from HF_TOKEN or HUGGING_FACE_ACCESS_TOKEN (environment first, then .env) and is never printed.

  python deploy/hf_space.py                        # create the Space if needed (private) and upload
  python deploy/hf_space.py --public               # ... and make it public, so anyone can open the site
  python deploy/hf_space.py --set-data-gov-key     # also store DATA_GOV_KEY from .env as a Space secret
  python deploy/hf_space.py --status               # build/run stage only
  python deploy/hf_space.py --dry-run              # build the upload folder and list it, upload nothing
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPELINE = [f"pipeline/{n}.py" for n in ("names", "config", "features", "facts", "stack", "verdict", "keep")]
MODELS = [*(f"data/model/{c}" for c in ("onion", "tomato", "potato", "carrot")), "data/model/multicrop_eval_report.json", "artifacts/eval_manifest.json"]
PATHS = ["web", "server", *PIPELINE, *MODELS, "requirements-site.txt", "requirements-v3.txt", ".dockerignore", "deploy/site.Dockerfile"]
SKIP = ("web/functions/", "web/wrangler.toml")  # Cloudflare-only; the Space runs server/site.py instead
PORT = 10000  # deploy/site.Dockerfile ENV PORT

SPACE_README = f"""---
title: MandiScreen
emoji: 🧅
colorFrom: green
colorTo: yellow
sdk: docker
app_port: {PORT}
short_description: Is today's mandi price fair? Onion, tomato, potato, carrot
---

# MandiScreen

Real government prices from markets in six Indian states, with a check of whether today's price is fair.
This Space runs the website (`server/site.py`) built from the project's last commit by `deploy/hf_space.py`.
Today's price from data.gov.in needs the `DATA_GOV_KEY` secret; without it the pages use the saved prices.
"""


def env_value(*names: str) -> str:
    """The first of these set in the environment, else in .env. Never printed."""
    for n in names:
        if os.environ.get(n, "").strip():
            return os.environ[n].strip()
    env = ROOT / ".env"
    if env.exists():
        # Like pipeline/fetch.py read_key: spaces around the name or value and a BOM are fine.
        pairs = {k.strip(): v for k, _, v in (line.partition("=") for line in env.read_text(encoding="utf-8-sig").splitlines()
                                              if "=" in line and not line.lstrip().startswith("#"))}
        for n in names:
            v = pairs.get(n, "").strip().strip('"').strip("'")
            if v:
                return v
    sys.exit(f"Set {' or '.join(names)} in the environment or .env")


def build_folder(out: Path) -> list[str]:
    """Write the Space's files into out, from the last commit only."""
    tar = subprocess.run(["git", "archive", "--format=tar", "HEAD", "--", *PATHS], cwd=ROOT, capture_output=True,
                         check=True).stdout
    files: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        for m in t.getmembers():
            if not m.isfile() or m.name.startswith(SKIP):
                continue
            dest = out / ("Dockerfile" if m.name == "deploy/site.Dockerfile" else m.name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(t.extractfile(m).read())  # type: ignore[union-attr]
            files.append(dest.relative_to(out).as_posix())
    (out / "README.md").write_text(SPACE_README, encoding="utf-8", newline="\n")
    files.append("README.md")
    for needed in ("Dockerfile", "server/site.py", "web/package-lock.json", "web/public/data/index.json"):
        assert needed in files, f"{needed} missing from the last commit"
    return sorted(files)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--space", help="owner/name (default: <your account>/mandiscreen)")
    ap.add_argument("--public", action="store_true", help="make the Space public (anyone can open the site)")
    ap.add_argument("--set-data-gov-key", action="store_true", help="store DATA_GOV_KEY from .env as a Space secret")
    ap.add_argument("--status", action="store_true", help="print the Space's stage and stop")
    ap.add_argument("--dry-run", action="store_true", help="build the folder, upload nothing")
    a = ap.parse_args()

    if a.dry_run:
        with tempfile.TemporaryDirectory() as tmp:
            files = build_folder(Path(tmp))
            size = sum((Path(tmp) / f).stat().st_size for f in files)
            print(f"{len(files)} files, {size / 1e6:.1f} MB; top level: {sorted({f.split('/')[0] for f in files})}")
        return

    from huggingface_hub import HfApi  # pip install huggingface_hub (only this script needs it)

    api = HfApi(token=env_value("HF_TOKEN", "HUGGING_FACE_ACCESS_TOKEN"))
    space = a.space or f"{api.whoami()['name']}/mandiscreen"
    host = "https://" + space.lower().replace("/", "-").replace("_", "-") + ".hf.space"
    if a.status:
        print(space, api.get_space_runtime(space).stage, host)
        return

    api.create_repo(space, repo_type="space", space_sdk="docker", private=not a.public, exist_ok=True)
    if a.public:
        api.update_repo_settings(space, repo_type="space", private=False)
    if a.set_data_gov_key:
        api.add_space_secret(space, "DATA_GOV_KEY", env_value("DATA_GOV_KEY"),
                             description="data.gov.in key for today's price (/api/live)")
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        files = build_folder(Path(tmp))
        # delete_patterns="*" mirrors the folder: files removed from the project leave the Space too (.gitattributes stays).
        api.upload_folder(repo_id=space, repo_type="space", folder_path=tmp, delete_patterns="*",
                          commit_message=f"Website from MandiScreen commit {head}")
    print(f"uploaded {len(files)} files from commit {head} to https://huggingface.co/spaces/{space}")
    print(f"site (after the build): {host}")


if __name__ == "__main__":
    main()
