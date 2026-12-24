"""The README and docs/VALIDATION.md must say what the result files say, and every file they point to must exist."""
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import readme_numbers as rn

README = rn.README.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def facts():
    return rn.facts()


def test_readme_numbers_match_the_result_files(facts):
    for pattern, values in rn.readme_rules(facts):
        found = re.findall(pattern, README)
        got = [list(x) if isinstance(x, tuple) else [x] for x in found]
        assert got == [values], f"{pattern}: README says {got}, the result files say {values}. Run python pipeline/readme_numbers.py"


def test_validation_page_is_the_generated_one(facts):
    assert rn.PAGE.read_text(encoding="utf-8") == rn.page(facts), "Run python pipeline/readme_numbers.py"


def test_a_wrong_number_or_a_lost_sentence_is_noticed(facts):
    wrong = README.replace("any of 3", "any of 9", 1)
    assert wrong != README and rn.fill(wrong, facts) == rn.fill(README, facts)
    with pytest.raises(ValueError):
        rn.fill(README.replace("impossible rows were removed", "rows went away"), facts)


def slug(heading: str) -> str:
    text = re.sub(r"[`*]", "", heading).strip().lower()
    return "".join(c for c in text if c in " -_" or unicodedata.category(c)[0] in "LN").replace(" ", "-")


@pytest.mark.parametrize("page", ["README.md", "docs/VALIDATION.md", "docs/MODEL_CARD.md", "docs/ARCHITECTURE.md", "docs/DEPLOY_FREE.md", "docs/SERVER.md"])
def test_links_and_pictures_exist(page):
    path = ROOT / page
    text = path.read_text(encoding="utf-8")
    anchors = {slug(h) for h in re.findall(r"^#+ (.+)$", text, re.M)}
    kept = set(subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines())
    for link in re.findall(r"\]\(([^)\s]+)\)|href=\"([^\"]+)\"", text):
        target = next(x for x in link if x)
        if target.startswith(("http://", "https://")):
            continue
        if target.startswith("#"):
            assert target[1:] in anchors, f"{page}: no heading for {target}"
            continue
        file = (path.parent / target.split("#")[0]).resolve().relative_to(ROOT).as_posix()
        assert file in kept, f"{page}: {target} is missing or not in git"


def test_files_named_in_the_readme_exist():
    text = README.split("## Run it yourself")[0]
    for name in re.findall(r"`((?:pipeline|web|tests|docs|data|artifacts)/[\w./-]+)`", README):
        assert (ROOT / name).exists(), name
    how = text.split("## How it works")[1].split("**The idea")[0]
    for name in re.findall(r"`(\w+\.py)`", how):
        assert (ROOT / "pipeline" / name).exists(), name


def test_every_picture_has_words_and_a_reasonable_size():
    shown = re.findall(r"!\[([^\]]*)\]\((docs/img/[^)]+)\)", README)
    assert len(shown) >= 9
    for words, file in shown:
        assert len(words) > 15, file
        assert (ROOT / file).stat().st_size < 600_000, file
    assert {Path(f).name for _, f in shown} == {p.name for p in (ROOT / "docs/img").glob("*.png")}, "a picture nobody sees, or one that is missing"
