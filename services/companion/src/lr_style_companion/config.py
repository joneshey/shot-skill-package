import os
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    workspace_dir: Path
    token: str = Field(min_length=8)
    service_version: str = "0.1.0"
    api_version: str = "v1"
    schema_version: str = "1.0"

    @classmethod
    def from_env(cls) -> "Settings":
        workspace = os.environ.get("LR_STYLE_WORKSPACE")
        token = os.environ.get("LR_STYLE_TOKEN")
        if not workspace or not token:
            raise RuntimeError("LR_STYLE_WORKSPACE and LR_STYLE_TOKEN are required")
        return cls(workspace_dir=Path(workspace), token=token)
