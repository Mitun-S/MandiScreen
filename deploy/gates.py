"""The six release gates of the dossier. Each one is run, not ticked off, and the result goes to artifacts/gates.json.

    python deploy/gates.py       needs Docker, Node, a browser, the built app and the Python requirements; runs on GitHub, see measure.yml

Fails when a gate fails, but writes the file first, so a failure is on record.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "gates.json"
LANGS = ("en", "ta", "hi", "mr", "te", "kn", "ml")


def run(*command: str, must_say: str) -> str:
    """A filter that matches no test also ends well, so the output must show that the test ran."""
    r = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    said = r.stdout + r.stderr
    if r.returncode or must_say not in said:
        raise AssertionError(said[-1500:])
    return said


def tests(*names: str) -> str:
    run(sys.executable, "-m", "pytest", "-q", *(f"tests/test_api.py::{n}" for n in names), must_say=" passed")
    return ", ".join(names)


def offline() -> str:
    run("node", "--test", "--test-reporter=spec", "--test-name-pattern=opens after a single visit", "tests/app.browser.mjs", must_say="✔ opens after a single visit")
    return "After one visit the server is switched off and the app still opens (tests/app.browser.mjs)"


def cold_start() -> str:
    said = run(sys.executable, "deploy/check_image.py", must_say="ready in")
    return next(x for x in said.splitlines() if "ready in" in x) + "; no setting given, read-only disk (deploy/check_image.py)"


def replay() -> str:
    return "Five equal votes at once count once: " + tests("test_five_equal_votes_at_once_count_once")


def corrupt() -> str:
    return "Refused in the RFC 9457 form (the successor of RFC 7807), nothing crashes: " + tests("test_screen_refuses_what_cannot_be_right", "test_nonsense_in_any_field_is_refused_politely", "test_no_prices_sent_break_the_server")


def manifest() -> str:
    m = json.loads((ROOT / "artifacts/eval_manifest.json").read_text(encoding="utf-8"))
    versions = json.loads((ROOT / "artifacts/reports/evaluation_versions.json").read_text(encoding="utf-8"))
    newest = versions[max(versions, key=int)]["onion"]["hash"]
    assert m["seed"] == 42 and m["split_rule"] and m["datasets"] and len(m["git_sha"]) == 40, m
    assert m["prediction_sha256_prefix"] == newest, f"the manifest is of another version: {m['prediction_sha256_prefix']} and {newest}"
    tests("test_the_saved_models_repeat_every_published_verdict", "test_a_changed_model_file_stops_the_start")
    return f"Commit {m['git_sha'][:7]}, seed 42, split and predictions {newest} belong together; the saved models repeat every published verdict"


def scope() -> str:
    for lang in LANGS:
        words = json.loads((ROOT / f"web/src/i18n/{lang}.json").read_text(encoding="utf-8"))
        assert all(words.get(k, "").strip() for k in ("why.notproof", "foot.notgov", "foot.source", "case.intro")), lang
    shown = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "web/src").glob("*.tsx"))
    assert all(f"t('{k}')" in shown for k in ("why.notproof", "foot.notgov", "foot.source", "case.intro"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Prove anything" in readme and "Government Open Data License - India" in readme and "CC BY 4.0" in readme
    return "'Not proof' and 'not a government website' are shown in 7 languages, and every data source is named with its licence"


GATES: tuple[tuple[str, str, Callable[[], str]], ...] = (
    ("G1 Offline", "Connection off: the app opens from what is saved", offline),
    ("G2 Cold start", "The Docker image starts with no setting at all", cold_start),
    ("G3 Replay", "The same vote sent 5 times at once: one row", replay),
    ("G4 Corrupt input", "Bad prices or nonsense: a polite refusal, no crash", corrupt),
    ("G5 Reproducible", "Results tied to code, seed, split and predictions", manifest),
    ("G6 Honest scope", "'Not proof' and the data licences are visible", scope),
)


def main() -> int:
    out, bad = [], 0
    for ident, what, check in GATES:
        try:
            result, evidence = "PASS", check()
        except Exception as e:
            result, evidence, bad = "FAIL", f"{type(e).__name__}: {e}"[-600:], bad + 1
        out.append({"id": ident, "test": what, "result": result, "evidence": evidence})
        print(result, ident, "|", evidence, flush=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    OUT.write_text(json.dumps({"run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "git": sha, "open": "The licence of MandiScreen's own code is not chosen yet", "gates": out}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
