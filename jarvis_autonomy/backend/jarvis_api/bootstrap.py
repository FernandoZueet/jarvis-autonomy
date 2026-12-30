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
        if option not in options:
            continue  # Standalone Docker uses environment variables.
        token = options.get(option)
        if token is not None and not isinstance(token, str):
            raise SystemExit("Invalid token configuration.")
        if token:
            env[variable] = token
        else:
            env.pop(variable, None)
    allow_prompts = options.get("mcp_allow_prompts", False)
    if not isinstance(allow_prompts, bool):
        raise SystemExit("Invalid MCP prompt setting.")
    if "mcp_allow_prompts" in options:
        env["JARVIS_MCP_ALLOW_PROMPTS"] = "true" if allow_prompts else "false"
    limit = options.get("daily_ai_limit", 100)
    if type(limit) is not int or not 0 <= limit <= 1000:
        raise SystemExit("Invalid daily AI dispatch limit.")
    if "daily_ai_limit" in options:
        env["JARVIS_DAILY_AI_LIMIT"] = str(limit)
    os.execvpe("gosu", ["gosu", "jarvis", *sys.argv[1:]], env)


if __name__ == "__main__":
    main()
