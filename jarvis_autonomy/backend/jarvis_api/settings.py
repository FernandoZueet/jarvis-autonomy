"""Process-level configuration."""
from dataclasses import dataclass, field
from pathlib import Path
import os
import re
from typing import Literal

@dataclass(frozen=True, slots=True)
class Settings:
    mode: Literal["ingress", "development"] = "ingress"
    data_dir: Path = Path("/data/jarvis")
    bridge_token: str | None = field(default=None, repr=False)
    task_token: str | None = field(default=None, repr=False)
    mcp_token: str | None = field(default=None, repr=False)
    mcp_allow_prompts: bool = False
    static_dir: Path = Path(__file__).resolve().parents[1] / "static"

    def __post_init__(self) -> None:
        for token in (self.bridge_token, self.task_token, self.mcp_token):
            if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
                raise ValueError("Invalid token format")
        tokens = [token for token in (self.bridge_token, self.task_token, self.mcp_token) if token]
        if len(tokens) != len(set(tokens)):
            raise ValueError("Capability tokens must be distinct")
    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.environ.get("JARVIS_MODE", "ingress")
        if mode not in ("ingress", "development"):
            raise ValueError("Invalid JARVIS_MODE")
        return cls(
            mode=mode,
            bridge_token=os.environ.get("JARVIS_BRIDGE_TOKEN") or None,
            task_token=os.environ.get("JARVIS_TASK_TOKEN") or None,
            mcp_token=os.environ.get("JARVIS_MCP_TOKEN") or None,
            mcp_allow_prompts=os.environ.get("JARVIS_MCP_ALLOW_PROMPTS", "false").lower() == "true",
            data_dir=Path(os.environ.get("JARVIS_DATA_DIR", "/data/jarvis")),
            static_dir=Path(os.environ.get("JARVIS_STATIC_DIR", str(cls().static_dir))),
        )
