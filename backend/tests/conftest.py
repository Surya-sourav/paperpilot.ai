import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("PAPERPILOT_MODEL", "offline")
os.environ.setdefault("PAPERPILOT_CHECKPOINTER", "memory")


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory) -> Path:
    from make_sample_pdf import build

    return Path(build(str(tmp_path_factory.mktemp("pdf") / "sample.pdf")))


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Fresh settings + paper store rooted in a temp dir for every test."""
    monkeypatch.setenv("PAPERPILOT_DATA_DIR", str(tmp_path))
    from paperpilot import config, retrieval, store as store_mod

    config.get_settings.cache_clear()
    store_mod.get_store.cache_clear()
    retrieval._index_for.cache_clear()
    yield store_mod.get_store()
    config.get_settings.cache_clear()
    store_mod.get_store.cache_clear()


@pytest.fixture()
def paper(store, sample_pdf):
    return store.add(sample_pdf.read_bytes(), "sample.pdf")
