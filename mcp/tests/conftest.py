"""Keep offline tests independent of operator credentials and bases.yaml."""
import os
from pathlib import Path

import pytest

if Path(__file__).with_name("extractor_source_fixtures.py").is_file():
    pytest_plugins = ("tests.extractor_source_fixtures",)


@pytest.fixture(autouse=True)
def isolated_operator_configuration(monkeypatch, tmp_path):
    """Use no local .env; individual tests provide their own explicit settings."""
    from extractor1c import mcp_server

    monkeypatch.setattr(mcp_server.runtime.config, "ENV_FILE", tmp_path / "absent.env")
    for name in list(os.environ):
        if name.startswith("EXTRACTOR_PROJECTS_"):
            monkeypatch.delenv(name)
