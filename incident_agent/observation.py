import json
from typing import Any

from incident_agent.events import digest
from incident_agent.timeutil import parse_time


def observe_logs(request: dict[str, Any]) -> dict[str, Any]:
    """Aggregate errors and successful requests for one route, environment and release in a window."""
    invalid = False

    def parse(content: str) -> list[Any]:
        nonlocal invalid
        records: list[Any] = []
        for line in content.split("\n"):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                invalid = True
        return records

    start = parse_time(request.get("from"))
    end = parse_time(request.get("now"))

    def in_window(timestamp: Any) -> bool:
        nonlocal invalid
        moment: float | None
        if isinstance(timestamp, int | float) and not isinstance(timestamp, bool):
            moment = float(timestamp) * 1000
        else:
            moment = parse_time(timestamp)
        if moment is None:
            invalid = True
            return False
        return start is not None and end is not None and start <= moment <= end

    route = request.get("route")
    environment = request.get("environment")
    release = request.get("release")
    events = [item for item in parse(request.get("events") or "") if isinstance(item, dict)]
    requests = [item for item in parse(request.get("requests") or "") if isinstance(item, dict)]
    errors = sum(
        1
        for event in events
        if (event.get("tags") or {}).get("route") == route
        and event.get("environment") == environment
        and event.get("release") == release
        and in_window(event.get("timestamp"))
    )
    successes = sum(
        1
        for item in requests
        if item.get("path") == route
        and item.get("release") == release
        and isinstance(item.get("status"), int)
        and not isinstance(item.get("status"), bool)
        and 200 <= item["status"] < 400
        and in_window(item.get("timestamp"))
    )
    deployment = request.get("deployment")
    deployed = isinstance(deployment, dict) and deployment.get("sha") == release
    return {
        "id": f"observation:{digest(request)[:20]}",
        "route": route,
        "environment": environment,
        "scope": {"route": route, "environment": environment},
        "release": release,
        "from": request.get("from"),
        "now": request.get("now"),
        "available": request.get("available"),
        "complete": bool(request.get("complete")) and not invalid,
        "errors": errors,
        "successes": successes,
        "fixMerged": request.get("fixMerged") or False,
        "fixDeployed": deployed,
        "deployedAt": deployment.get("at")
        if isinstance(deployment, dict) and deployment.get("at")
        else request.get("now"),
    }
