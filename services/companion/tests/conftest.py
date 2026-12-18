from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lr_style_companion.app import create_app
from lr_style_companion.config import Settings

TEST_TOKEN = "test-token-1234"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(workspace_dir=tmp_path / "workspace", token=TEST_TOKEN)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}
