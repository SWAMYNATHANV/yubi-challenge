"""Sample results are frozen: any numerical change must be deliberate."""
import json

from bond_engine.batch import price_batch
from bond_engine.cli import load_records

from conftest import ROOT


def test_sample_output_matches_expected_exactly():
    expected = json.loads((ROOT / "data/expected_output.json").read_text())["results"]
    assert price_batch(load_records(ROOT / "data/sample_bonds.json")) == expected
