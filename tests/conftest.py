from __future__ import annotations

from pathlib import Path

import pytest

from runrepeat_ingest.config import Config


FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        storage_path=tmp_path / "storage" / "runrepeat.duckdb",
        output_path=tmp_path / "exports",
        raw_pages_path=tmp_path / "raw",
    )
