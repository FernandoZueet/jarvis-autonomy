"""Process-level configuration."""
from dataclasses import dataclass
from pathlib import Path
import os
from typing import Literal

@dataclass(frozen=True, slots=True)
class Settings:
    mode: Literal["ingress", "development"] = "ingress"
    data_dir: Path = Path("/data/jarvis")
    static_dir: Path = Path(__file__).resolve().parents[1] / "static"

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.environ.get("JARVIS_MODE", "ingress")
        if mode not in ("ingress", "development"):
            raise ValueError("Invalid JARVIS_MODE")
        return cls(
            mode=mode,
            data_dir=Path(os.environ.get("JARVIS_DATA_DIR", "/data/jarvis")),
            static_dir=Path(os.environ.get("JARVIS_STATIC_DIR", str(cls().static_dir))),
        )
