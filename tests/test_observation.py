import json
from typing import Any

from incident_agent.lifecycle import assess_lifecycle
from incident_agent.observation import observe_logs

BASE = {
    "id": "obs-1",
    "now": "2026-10-25T12:20:00Z",
    "from": "2026-10-25T12:00:00Z",
    "route": "/api/search",
    "environment": "lab",
    "available": True,
    "complete": True,
    "errors": 0,
    "successes": 10,
    "release": "a" * 40,
    "deployedAt": "2026-10-25T11:55:00Z",
    "fixMerged": True,
    "fixDeployed": True,
    "scope": {"route": "/api/search", "environment": "lab"},
}
CONFIG = {"minSuccesses": 3, "windowMinutes": 15}


def test_lifecycle_table_order() -> None:
    assert assess_lifecycle({**BASE, "errors": -1}, None, CONFIG)["reason"] == "INVALID_OBSERVATION"
    assert assess_lifecycle({**BASE, "complete": False}, None, CONFIG)["status"] == "unknown"
    assert assess_lifecycle({**BASE, "route": "/api/cart"}, None, CONFIG)["reason"] == "SCOPE_MISMATCH"
    assert assess_lifecycle({**BASE, "errors": 1}, None, CONFIG)["status"] == "repeated"
    reg = assess_lifecycle({**BASE, "errors": 1}, "fixed_deployed_confirmed", CONFIG)
    assert reg["status"] == "regression"
    for fragment in ("obs-1", BASE["release"], BASE["from"], BASE["now"], "решения человека"):
        assert fragment in reg["recommendation"]
    assert "по решению человека" not in reg["recommendation"]
    assert assess_lifecycle({**BASE, "fixDeployed": False}, None, CONFIG)["reason"] == "MERGED_NOT_DEPLOYED"
    assert assess_lifecycle({**BASE, "successes": 1}, None, CONFIG)["reason"] == "NO_TRAFFIC"
    assert assess_lifecycle({**BASE, "fixDeployed": False, "fixMerged": False}, None, CONFIG)["status"] == "quiet"
    assert assess_lifecycle({**BASE, "from": "2026-10-25T12:10:00Z"}, None, CONFIG)["reason"] == "WINDOW_INCOMPLETE"
    assert assess_lifecycle(BASE, None, CONFIG)["status"] == "fixed_deployed_confirmed"


def test_observe_logs_filters_and_corruption() -> None:
    release = "b" * 40
    logs: dict[str, Any] = {
        "events": "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-10-25T12:05:00Z",
                        "environment": "lab",
                        "release": release,
                        "tags": {"route": "/api/search"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-10-25T12:05:00Z",
                        "environment": "prod",
                        "release": release,
                        "tags": {"route": "/api/search"},
                    }
                ),
            ]
        ),
        "requests": "\n".join(
            [
                json.dumps(
                    {"timestamp": "2026-10-25T12:05:00Z", "path": "/api/search", "release": release, "status": 200}
                ),
                json.dumps(
                    {"timestamp": "2026-10-25T12:05:00Z", "path": "/api/search", "release": release, "status": 500}
                ),
            ]
        ),
        "route": "/api/search",
        "environment": "lab",
        "release": release,
        "from": "2026-10-25T12:00:00Z",
        "now": "2026-10-25T12:20:00Z",
        "available": True,
        "complete": True,
        "deployment": {"sha": release, "at": "2026-10-25T11:58:00Z"},
    }
    obs = observe_logs(logs)
    assert obs["errors"] == 1 and obs["successes"] == 1 and obs["fixDeployed"] is True and obs["complete"] is True
    dirty = observe_logs({**logs, "requests": logs["requests"] + "\n{broken"})
    assert dirty["complete"] is False
