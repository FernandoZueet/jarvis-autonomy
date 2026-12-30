"""Generate installation-scoped credentials without manual configuration."""
from dataclasses import replace
import json
import os
import secrets
from tempfile import NamedTemporaryFile

from .settings import Settings


def provision_credentials(config: Settings) -> Settings:
    if not config.automatic_credentials:
        return config
    config.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = config.data_dir / "credentials.json"
    names = ("bridge_token", "task_token", "mcp_token")
    if path.exists():
        stored = json.loads(path.read_text())
        if not isinstance(stored, dict) or set(stored) != set(names) or not all(isinstance(value, str) for value in stored.values()):
            raise ValueError("Invalid stored credential configuration")
        # Validate before using any persisted credential.
        return replace(config, **stored)
    values = {name: getattr(config, name) or secrets.token_urlsafe(32) for name in names}
    effective = replace(config, **values)
    with NamedTemporaryFile(mode="w", dir=config.data_dir, delete=False) as handle:
        temp_path = handle.name
        try:
            json.dump(values, handle)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp_path, path)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
    return effective
