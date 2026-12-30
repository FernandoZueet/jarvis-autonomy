"""Process-level configuration."""
from dataclasses import dataclass, field
from pathlib import Path
import os
import re
import json
from typing import Literal

@dataclass(frozen=True, slots=True)
class Settings:
    mode: Literal["ingress", "development"] = "ingress"
    data_dir: Path = Path("/data/jarvis")
    bridge_token: str | None = field(default=None, repr=False)
    task_token: str | None = field(default=None, repr=False)
    mcp_token: str | None = field(default=None, repr=False)
    mcp_allowed_scripts: frozenset[str] = frozenset()
    static_dir: Path = Path(__file__).resolve().parents[1] / "static"

    def __post_init__(self) -> None:
        for token in (self.bridge_token, self.task_token, self.mcp_token):
            if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
                raise ValueError("Invalid token format")
        tokens = [token for token in (self.bridge_token, self.task_token, self.mcp_token) if token]
        if len(tokens) != len(set(tokens)):
            raise ValueError("Capability tokens must be distinct")
        if len(self.mcp_allowed_scripts) > 100 or any(not re.fullmatch(r"script\.[a-z0-9_]{1,100}", item)
                                                    for item in self.mcp_allowed_scripts):
            raise ValueError("Invalid MCP script allowlist")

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
            mcp_allowed_scripts=frozenset(json.loads(os.environ.get("JARVIS_MCP_ALLOWED_SCRIPTS", "[]"))),
            data_dir=Path(os.environ.get("JARVIS_DATA_DIR", "/data/jarvis")),
            static_dir=Path(os.environ.get("JARVIS_STATIC_DIR", str(cls().static_dir))),
        )
