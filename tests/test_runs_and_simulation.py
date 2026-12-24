"""The run list (pipeline/runs.py) and the federated learning simulation (pipeline/fl_sim.py)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fl_sim
import runs


def test_a_run_is_added_once_and_older_lines_stay(tmp_path):
    file = tmp_path / "runs.jsonl"
    first = runs.add("try", {"score": 1}, {"depth": 3}, file=file)
    before = file.read_bytes()
    assert runs.add("try", {"score": 1}, {"depth": 3}, file=file) is None
    assert runs.add("try", {"score": 2}, {"depth": 3}, file=file)
    assert file.read_bytes().startswith(before) and len(runs.read(file)) == 2
    assert first["prices"] == runs.fingerprint() and first["seed"] == 42 and first["libraries"]["lightgbm"]


def test_every_version_and_the_simulation_are_on_the_list():
    listed = runs.read()
    versions = json.loads((ROOT / "artifacts/reports/evaluation_versions.json").read_text(encoding="utf-8"))
    for version, results in versions.items():
        assert any(r["kind"] == "evaluation" and r["settings"] == {"version": version} and r["results"] == results for r in listed), version
    report = json.loads(fl_sim.OUT.read_text(encoding="utf-8"))
    last = [r for r in listed if r["kind"] == "fl_simulation"][-1]["results"]
    assert last == {r["setting"]: {k: v for k, v in r.items() if k != "setting"} for r in report["results"]}


@pytest.fixture(scope="module")
def rows():
    rng, out = np.random.default_rng(42), []
    for part, n in (("train", 600), ("test", 300)):
        for state, shift in (("KA", 0.0), ("KL", 1.0), ("MH", -1.0)):
            y = rng.integers(0, 2, n)
            out.append(pd.DataFrame({"part": part, "state": state, "kind": np.where(y == 1, "ring1", "real"), "y": y, "w": 1.0, "a": rng.normal(shift, 1, n) + 2.5 * y, "b": rng.normal(0, 3, n)}))
    return pd.concat(out, ignore_index=True)


def test_sharing_weights_comes_close_to_sharing_the_rows(rows):
    got = fl_sim.judge(rows, ["a", "b"])
    s = got["settings"]
    assert set(s) == {"alone", "federated", "together"} and set(got["states"]) == {"KA", "KL", "MH"}
    assert s["together"]["macro_f1"] > 0.6 and abs(s["federated"]["macro_f1"] - s["together"]["macro_f1"]) < 0.03
    assert all(v["real_flagged"] < 0.12 for v in s.values())
    assert got == fl_sim.judge(rows, ["a", "b"])  # nothing random


def test_the_shared_scale_equals_the_scale_of_all_rows_together(rows):
    x = rows[["a", "b"]].to_numpy()
    nodes = {s: {"x": x[(rows["state"] == s).to_numpy()]} for s in ("KA", "KL", "MH")}
    mean, spread = fl_sim.shared_scale(nodes)
    assert np.allclose(mean, x.mean(axis=0)) and np.allclose(spread, x.std(axis=0))


def test_one_step_on_one_state_is_the_same_everywhere(rows):
    """With a single state there is nothing to average: all three ways must give the same weights."""
    one = rows[(rows["state"] == "KL") & (rows["part"] == "train")]
    models = fl_sim.train({"KL": {"x": one[["a", "b"]].to_numpy(), "y": one["y"].to_numpy(float), "w": one["w"].to_numpy()}})
    a, f, t = (models[k]["KL"][1] for k in ("alone", "federated", "together"))
    assert np.allclose(a, f) and np.allclose(a, t)


def test_the_report_says_simulation_and_the_readme_says_what_it_found():
    report = json.loads(fl_sim.OUT.read_text(encoding="utf-8"))
    macro = {k: next(r["macro_f1"] for r in report["results"] if r["setting"] == name) for k, name in fl_sim.NAMES.items()}
    assert report["simulation"] is True and "No state took part" in report["note"] and fl_sim.verdict(macro) in report["note"]
    says = "sharing only weights did as well as pooling all data, but neither beat each state training alone" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert says == (abs(macro["federated"] - macro["together"]) <= 0.01 and macro["alone"] >= max(macro.values()))
