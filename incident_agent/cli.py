"""Working CLI: ingest SDK events, run the agent or call an evaluation operation on JSON files."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from incident_agent.acceptance import execute
from incident_agent.events import ingest
from incident_agent.pipeline import run_pipeline


def load_env(path: Path) -> None:
    """Read KEY=value lines from .env without overriding the environment."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() and not line.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--command", default="run")
    parser.add_argument("--input")
    parser.add_argument("--output", default="var/result.json")
    parser.add_argument("--events")
    parser.add_argument("--run-id")
    parser.add_argument("--release")
    args = parser.parse_args()
    load_env(Path(".env"))
    result: Any
    if args.command == "ingest":
        if not args.events:
            parser.error("--events is required")
        result = ingest(Path(args.events).read_text(), {"runId": args.run_id, "release": args.release})
    elif args.command == "run":
        if not args.input:
            parser.error("--input is required")
        result = asyncio.run(run_pipeline(json.loads(Path(args.input).read_text())))
    else:
        if not args.input:
            parser.error("--input is required for operation commands")
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        payload.setdefault("operation", args.command)
        result = asyncio.run(execute(payload))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        file.write(text)
    print(text)


if __name__ == "__main__":
    main()
