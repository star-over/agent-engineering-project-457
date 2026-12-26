from typing import Any

from incident_agent.timeutil import is_count, parse_time


def assess_lifecycle(observation: dict[str, Any], previous: str | None, config: dict[str, Any]) -> dict[str, Any]:
    """Evaluate deployment status; data gaps and unlaunched fixes never confirm a repair."""
    release = observation.get("release")
    min_successes = config.get("minSuccesses", 3)
    window_minutes = config.get("windowMinutes", 15)

    def result(status: str, reason: str) -> dict[str, Any]:
        lifecycle: dict[str, Any] = {
            "status": status,
            "reason": reason,
            "refs": [observation.get("id")],
            "observedAt": observation.get("now"),
        }
        if status == "regression":
            lifecycle["recommendation"] = (
                f"По наблюдению {observation.get('id')} ошибка вернулась на SHA {release} в окне с "
                f"{observation.get('from')} по {observation.get('now')}. Проверьте запущенный релиз и причину "
                "возврата ошибки. Выберите новое исправление или возврат к проверенной версии после оценки "
                "последствий для данных. Исходная версия могла содержать ошибку. Откат требует решения человека."
            )
        return lifecycle

    now = parse_time(observation.get("now"))
    start = parse_time(observation.get("from"))
    if (
        not is_count(observation.get("errors"))
        or not is_count(observation.get("successes"))
        or now is None
        or start is None
        or now < start
        or not release
    ):
        return result("unknown", "INVALID_OBSERVATION")
    if not observation.get("available") or not observation.get("complete"):
        return result("unknown", "DATA_GAP")
    scope = observation.get("scope") or {}
    if observation.get("route") != scope.get("route") or observation.get("environment") != scope.get("environment"):
        return result("unknown", "SCOPE_MISMATCH")
    if observation["errors"] > 0:
        return result("regression" if previous == "fixed_deployed_confirmed" else "repeated", "ERRORS_OBSERVED")
    if observation.get("fixMerged") and not observation.get("fixDeployed"):
        return result("unknown", "MERGED_NOT_DEPLOYED")
    if observation["successes"] < min_successes:
        return result("unknown", "NO_TRAFFIC")
    if not observation.get("fixDeployed"):
        return result("quiet", "NO_ERRORS_OBSERVED")
    deployed = parse_time(observation.get("deployedAt"))
    if deployed is None or start < deployed or now - start < window_minutes * 60000:
        return result("unknown", "WINDOW_INCOMPLETE")
    return result("fixed_deployed_confirmed", "DEPLOY_AND_TRAFFIC_CONFIRMED")
