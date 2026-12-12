"""Python 3.8 compatibility (requires-python >= 3.8): no stdlib API that 3.8 lacks."""

import importlib
import importlib.resources
import os

import pytest

import pyznap.utils


@pytest.fixture
def utils_without_resources_files(monkeypatch):
    """pyznap.utils reloaded with importlib.resources as on Python 3.8 (no 'files')."""
    monkeypatch.delattr(importlib.resources, 'files', raising=False)
    try:
        yield importlib.reload(pyznap.utils)
    finally:
        monkeypatch.undo()
        importlib.reload(pyznap.utils)


def test_utils_imports_without_importlib_resources_files(utils_without_resources_files):
    assert utils_without_resources_files.SNAPSHOT_TYPES


def test_create_config_writes_packaged_sample(utils_without_resources_files, tmp_path):
    path = tmp_path / 'etc-pyznap'
    utils_without_resources_files.create_config(str(path))
    sample = os.path.join(os.path.dirname(pyznap.utils.__file__), 'config', 'pyznap.conf')
    with open(sample, encoding='utf-8') as fh:
        expected = fh.read()
    assert (path / 'pyznap.conf').read_text(encoding='utf-8') == expected
