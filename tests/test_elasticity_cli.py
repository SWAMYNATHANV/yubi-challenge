import json
import math
import random

import pytest

from bond_engine.cli import load_records, main
from bond_engine.elasticity import estimate, estimate_from_csv, t_critical
from bond_engine.errors import BondError

from conftest import ROOT


def test_exact_power_law_is_recovered():
    fit = estimate([(p, 500 * p ** -1.7) for p in (90, 95, 100, 105, 110)])["log_log"]
    assert fit["elasticity"] == pytest.approx(-1.7, abs=1e-8)
    assert fit["classification"] == "ELASTIC"


def test_order_does_not_matter():
    rows = [(90 + i, 1000 - 7 * i + (i % 3)) for i in range(20)]
    shuffled = rows[:]
    random.Random(1).shuffle(shuffled)
    assert estimate(rows) == estimate(shuffled)


def test_arc_midpoint():
    assert estimate([(9, 110), (11, 90)])["arc_midpoint"][0]["elasticity"] == pytest.approx(-1.0)


def test_repeated_price_only_is_rejected():
    with pytest.raises(BondError):
        estimate([(100, 5), (100, 6), (100, 7)])


@pytest.mark.parametrize("bad", [(0, 1), (-1, 1), (1, -1), (math.nan, 1), (1, math.inf)])
def test_invalid_observations(bad):
    with pytest.raises(BondError):
        estimate([(100, 10), (101, 9), bad])


def test_zero_quantity_excluded_with_warning():
    out = estimate([(1, 10), (2, 5), (3, 3), (4, 0)])
    assert out["log_log"]["sample_size"] == 3
    assert any("zero-quantity" in w for w in out["warnings"])


def test_outlier_is_flagged_not_removed():
    rows = [(p, 10000 / p * (1 + 0.001 * (p % 3))) for p in range(90, 111)] + [(100, 500)]
    fit = estimate(rows)["log_log"]
    assert fit["sample_size"] == 22 and len(fit["possible_outliers"]) == 1


def test_t_critical_table_values():
    assert t_critical(1) == pytest.approx(12.7062047, abs=1e-6)
    assert t_critical(10) == pytest.approx(2.2281389, abs=1e-6)


def test_bad_series_does_not_affect_others(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("series_id,price,quantity\nA,1,10\nA,2,5\nB,x,1\nB,2,2\n")
    out = estimate_from_csv(path)
    assert out["A"]["status"] == "OK" and out["B"]["status"] == "ERROR"


def test_cli_runs_samples(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert main(["price", "--input", str(ROOT / "data/sample_bonds.json"),
                 "--output", str(out)]) == 0
    results = json.loads(out.read_text())["results"]
    assert sum(r["status"] == "OK" for r in results) == len(results) - 1   # one bad on purpose
    assert main(["price", "--strict", "--input", str(ROOT / "data/sample_bonds.json")]) == 1
    assert main(["elasticity", "--input", str(ROOT / "data/sample_demand.csv")]) == 0


@pytest.mark.parametrize("text", ["{", '{"bonds": 1}', "[" + "9" * 5000 + "]", '[{"a":1,"a":2}]', "[" * 100000])
def test_malformed_files(tmp_path, text, capsys):
    path = tmp_path / "x.json"
    path.write_text(text)
    with pytest.raises(BondError):
        load_records(path)
    assert main(["price", "--input", str(path)]) == 2
