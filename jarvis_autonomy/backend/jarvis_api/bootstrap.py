"""Read Supervisor options before dropping privileges; never echo the token."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys


def main() -> None:
    options_path = Path("/data/options.json")
    options = json.loads(options_path.read_text(encoding="utf-8")) if options_path.exists() else {}
    env = os.environ.copy()
    for option, variable in (("bridge_token", "JARVIS_BRIDGE_TOKEN"), ("task_token", "JARVIS_TASK_TOKEN"), ("mcp_token", "JARVIS_MCP_TOKEN")):
        token = options.get(option)
        if token is not None and not isinstance(token, str):
            raise SystemExit("Invalid token configuration.")
        if token:
            env[variable] = token
        else:
            env.pop(variable, None)
    scripts = options.get("mcp_allowed_scripts", [])
    if not isinstance(scripts, list) or any(not isinstance(item, str) for item in scripts):
        raise SystemExit("Invalid MCP scripts configuration.")
    env["JARVIS_MCP_ALLOWED_SCRIPTS"] = json.dumps(scripts)
    os.execvpe("gosu", ["gosu", "jarvis", *sys.argv[1:]], env)


if __name__ == "__main__":
    main()
