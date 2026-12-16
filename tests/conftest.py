import shutil
from pathlib import Path

import pytest

from dispute_desk.synth.generate import generate


@pytest.fixture(scope="session")
def generated(tmp_path_factory) -> Path:
    """Full-size synthetic world, made once per test run."""
    out = tmp_path_factory.mktemp("gen")
    generate(seed=7, out_dir=out)
    return out


@pytest.fixture()
def db_copy(generated, tmp_path) -> Path:
    """A private copy of the bank database a test may change."""
    p = tmp_path / "bank.db"
    shutil.copy(generated / "bank.db", p)
    return p
