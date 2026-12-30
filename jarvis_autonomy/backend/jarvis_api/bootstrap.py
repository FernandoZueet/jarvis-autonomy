"""Read Supervisor options before dropping privileges; never echo the token."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys


def main() -> None:
    options_path = Path("/data/options.json")
    options = json.loads(options_path.read_text(encoding="utf-8")) if options_path.exists() else {}
    token = options.get("bridge_token")
    if token is not None and not isinstance(token, str):
        raise SystemExit("Invalid bridge token configuration.")
    env = os.environ.copy()
    if token:
        env["JARVIS_BRIDGE_TOKEN"] = token
    else:
        env.pop("JARVIS_BRIDGE_TOKEN", None)
    os.execvpe("gosu", ["gosu", "jarvis", *sys.argv[1:]], env)


if __name__ == "__main__":
    main()
