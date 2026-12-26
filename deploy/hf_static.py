"""Put the built website on a free Hugging Face **static** Space. Guide: docs/DEPLOY_FREE.md.

Static Spaces are free on every Hugging Face account (no card, no PRO). There is no server there, so today's price
comes from the build: run web/scripts/today.ts with DATA_GOV_KEY before `npm run build` (the GitHub Action
.github/workflows/deploy-free.yml does all of it every day). Votes stay hidden: they need a server with storage.

What goes up: the built folder (web/dist: the app, its data for all four crops, today.json) and a Space README.
Nothing else: no source code, pipeline, models, raw data or .env. The token is read from HF_TOKEN or
HUGGING_FACE_ACCESS_TOKEN (environment first, then .env) and is never printed.

  python deploy/hf_static.py                    # upload web/dist to <your account>/mandiscreen (public website)
  python deploy/hf_static.py --private          # only you can open it (while signed in to Hugging Face)
  python deploy/hf_static.py --dist other/dist --space owner/name
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hf_space import ROOT, env_value  # same token rules as the Docker Space script

README = """---
title: MandiScreen
emoji: 🧅
colorFrom: green
colorTo: yellow
sdk: static
app_file: index.html
short_description: Is today's mandi price fair? Onion, tomato, potato, carrot
---

# MandiScreen

Real government prices from markets in six Indian states (onion, tomato, potato, carrot), with a check of whether
today's price is fair. This Space holds only the built website, uploaded by `deploy/hf_static.py` from commit {commit}.
Today's prices were fetched while it was built: {today}
"""


def check_dist(dist: Path) -> str:
    """The folder must be a full build; returns what today.json says (or why there is none)."""
    for needed in ("index.html", "sw.js", "data/index.json", "data/crops/tomato.json", "data/crops/potato.json",
                   "data/crops/carrot.json"):
        if not (dist / needed).exists():
            sys.exit(f"{dist / needed} is missing: build the app first (cd web; npm run build)")
    today = dist / "data" / "today.json"
    if not today.exists():
        return "no today.json in this build (run web/scripts/today.ts with DATA_GOV_KEY before building)."
    return str(json.loads(today.read_text(encoding="utf-8")).get("note", ""))


# Unpacks the app's main code file and starts it. The other code files import that same file by its address, so the page
# maps the address to the unpacked copy. Older browsers, or a failed download, take the plain file.
LOADER = """<script>(async () => {
  const main = '%s'
  try {
    if (!HTMLScriptElement.supports?.('importmap')) throw 0
    const r = await fetch(main + 'z')
    if (!r.ok) throw 0
    const code = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).text()
    const map = Object.assign(document.createElement('script'), { type: 'importmap' })
    map.textContent = JSON.stringify({ imports: { [main]: URL.createObjectURL(new Blob([code], { type: 'text/javascript' })), '@assets/': '/assets/' } })
    document.head.append(map)
  } catch {}
  if (document.readyState === 'loading') await new Promise((ok) => addEventListener('DOMContentLoaded', ok))
  import(main)
})()</script>"""


def pack_code(code: str, address: str) -> str:
    """The main code file, made to work from an unpacked copy, which has no folder of its own to find other files from."""
    code = re.sub(r"""import\((["'`])\./""", r"import(\1@assets/", code)
    code = code.replace("import.meta.resolve", "null").replace("import.meta.url", f"(location.origin+'{address}')")
    left = re.findall(r"""import\.meta.{20}|(?:from|import)\s*\(?["'`]\.{1,2}/.{20}""", code)
    if left:
        sys.exit(f"{address} finds other files in a way pack_code does not know: {left[:3]}")
    return code


def pack(site: Path) -> int:
    """Static Spaces send every file uncompressed: index.json is 246 KB instead of 37 KB, the code 290 KB instead of 94 KB.
    So a gzipped copy goes next to each data file (index.jsonz) and the main code file (.jsz), and the page is told to use
    them (web/src/data.ts, web/public/sw.js, LOADER). The plain files stay, for browsers that cannot unpack and for anyone
    who reads the data. The one file per market stays plain: they are small, and a second copy of 1,400 files would slow
    the upload down. Returns how many copies were made."""
    page = site / "index.html"
    text = page.read_text(encoding="utf-8")
    files = [p for p in sorted((site / "data").rglob("*.json")) if "series" not in p.relative_to(site).parts]
    for p in files:
        p.with_suffix(".jsonz").write_bytes(gzip.compress(p.read_bytes(), 9, mtime=0))
    if 'name="packed"' not in text:
        entry = re.findall(r'<script type="module" crossorigin src="(/assets/[^"]+\.js)"></script>', text)
        charset = '<meta charset="UTF-8" />'  # stays first: a browser looks for it in the first 1,024 bytes only
        if text.count(charset) != 1 or len(entry) != 1:
            sys.exit(f"{page} should have one {charset} and one main code file, found {entry}")
        code = pack_code((site / entry[0].lstrip("/")).read_text(encoding="utf-8"), entry[0])
        (site / f"{entry[0].lstrip('/')}z").write_bytes(gzip.compress(code.encode(), 9, mtime=0))
        # Without the font line the browser asks for the letters only after the code has run.
        head = '<meta name="packed" content="gzip">' + LOADER % entry[0] + '<link rel="preload" href="/data/index.jsonz" as="fetch" crossorigin>'
        head += "".join(f'<link rel="preload" href="/assets/{p.name}" as="font" type="font/woff2" crossorigin>' for p in (site / "assets").glob("anek-latin-latin-wght-normal-*.woff2"))
        text = re.sub(r'\s*<script type="module"[^>]*></script>', "", text)
        page.write_text(text.replace(charset, charset + head), encoding="utf-8", newline="\n")
    return len(files) + 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", default=str(ROOT / "web" / "dist"), help="the built site (default web/dist)")
    ap.add_argument("--space", help="owner/name (default: <your account>/mandiscreen)")
    ap.add_argument("--private", action="store_true", help="keep the Space private (only you can open it)")
    ap.add_argument("--pack-only", metavar="FOLDER", help="only add the gzipped copies to this built folder, upload nothing (for the tests)")
    a = ap.parse_args()
    if a.pack_only:
        print(f"packed {pack(Path(a.pack_only))} files")
        return

    dist = Path(a.dist).resolve()
    today = check_dist(dist)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or "unknown"

    from huggingface_hub import HfApi  # pip install huggingface_hub (only the deploy scripts need it)

    api = HfApi(token=env_value("HF_TOKEN", "HUGGING_FACE_ACCESS_TOKEN"))
    space = a.space or f"{api.whoami()['name']}/mandiscreen"
    api.create_repo(space, repo_type="space", space_sdk="static", private=a.private, exist_ok=True)
    api.update_repo_settings(space, repo_type="space", private=a.private)
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        shutil.copytree(dist, site)
        (site / "README.md").write_text(README.format(commit=commit, today=today), encoding="utf-8", newline="\n")
        pack(site)
        files = sum(1 for p in site.rglob("*") if p.is_file())
        # delete_patterns="*" mirrors the build: files gone from it leave the Space too (.gitattributes stays).
        api.upload_folder(repo_id=space, repo_type="space", folder_path=site, delete_patterns="*",
                          commit_message=f"Website built from MandiScreen commit {commit}")
    host = getattr(api.space_info(space), "host", None) or "https://" + space.lower().replace("/", "-").replace("_", "-") + ".static.hf.space"
    print(f"uploaded {files} files to https://huggingface.co/spaces/{space} ({'private' if a.private else 'public'})")
    print(f"today's prices: {today}")
    print(f"site: {host}")


if __name__ == "__main__":
    main()
