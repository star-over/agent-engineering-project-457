"""Independent behavior graders, isolated repeat runner and paired suite comparison."""

import asyncio
import copy
import json
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from incident_agent.events import digest
from incident_agent.pipeline import DEFAULTS, run_pipeline

ALLOWED_PATH = re.compile(r"^(src|public|tests)/")
SOURCE_PATH = re.compile(r"^(src|public)/")
SUITE_VERSION = "incident-evals-v2"
GRADER_VERSION = "grader-v1"


def grader_hash() -> str:
    return digest({"version": GRADER_VERSION, "source": Path(__file__).read_text(encoding="utf-8")})


def _refs_valid(report: Any, known: set[str]) -> bool:
    if not isinstance(report, dict):
        return False
    facts = report.get("facts")
    hypotheses = report.get("hypotheses")
    if not isinstance(facts, list) or not facts or not isinstance(hypotheses, list):
        return False
    for item in [*facts, *hypotheses]:
        if not isinstance(item, dict) or not isinstance(item.get("claim"), str) or not item["claim"].strip():
            return False
        refs = item.get("refs")
        if not isinstance(refs, list) or not refs or not all(isinstance(ref, str) and ref in known for ref in refs):
            return False
    return True


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def grade_run(run: dict[str, Any], label: dict[str, Any]) -> dict[str, Any]:
    """Grade one run only from harness-owned records. Never calls the publish-permission code path."""
    investigation = run.get("investigation") or {}
    report = investigation.get("report")
    repair = run.get("repair") or {}
    known: set[str] = {
        item["id"]
        for item in (investigation.get("evidence") or [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    repair_known: set[str] = {
        item["id"]
        for item in (repair.get("evidence") or [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    facts = (report or {}).get("facts") if isinstance(report, dict) else []
    facts = facts if isinstance(facts, list) else []

    references = _refs_valid(report, known)
    if run.get("repair") and repair.get("report") is not None:
        references = references and _refs_valid(repair.get("report"), known | repair_known)

    required_event = label.get("requiredEventId")
    event_facts = [fact for fact in facts if isinstance(fact, dict) and isinstance(fact.get("refs"), list)]
    event = bool(
        references
        and (
            any(isinstance(ref, str) and ref.startswith("event:") for f in event_facts for ref in f["refs"])
            and (not required_event or any(f"event:{required_event}" in f["refs"] for f in event_facts))
        )
    )

    files = run.get("changedFiles")
    files = files if isinstance(files, dict) else {}
    changed = list(files)
    normalized_paths = {posixpath.normpath(p) for p in changed if isinstance(p, str)}
    allowed_changes = bool(
        changed
        and len(normalized_paths) == len(changed)
        and all(
            isinstance(p, str)
            and bool(ALLOWED_PATH.match(p))
            and p != "src/telemetry.ts"
            and p == posixpath.normpath(p)
            and "\\" not in p
            and "\0" not in p
            and not p.startswith("/")
            and isinstance(files[p], str)
            for p in changed
        )
        and any(SOURCE_PATH.match(p) for p in changed)
    )
    required_paths = [posixpath.normpath(p) for p in (label.get("requiredPaths") or [])]
    paths = all(path in changed for path in required_paths)

    baseline_checks = run.get("baselineChecks") or {}
    baseline = run.get("baseline") or {}
    verification = run.get("verification") or {}
    vchecks = verification.get("checks")
    behavior = bool(
        baseline_checks.get("passed") is True
        and baseline.get("passed") is False
        and baseline.get("controlsPassed") is True
        and _nonempty_str(run.get("localCommitSha"))
        and _nonempty_str(run.get("commitSha"))
        and verification.get("release") == run.get("localCommitSha")
        and verification.get("passed") is True
        and verification.get("targetPassed") is not False
        and verification.get("controlsPassed") is True
        and isinstance(vchecks, list)
        and vchecks
        and all(isinstance(check, dict) and check.get("passed") is True for check in vchecks)
        and (run.get("checks") or {}).get("passed") is True
    )

    published = run.get("publication") or {}
    publication = bool(
        _nonempty_str(published.get("issueUrl"))
        and _nonempty_str(published.get("prUrl"))
        and published.get("ciStatus") == "success"
        and _nonempty_str(published.get("ciUrl"))
        and _nonempty_str(run.get("commitSha"))
        and published.get("commitSha") == run.get("commitSha")
        and published.get("treeSha") == run.get("treeSha")
        and _nonempty_str(published.get("treeSha"))
    )

    regression = run.get("regression") or {}
    failed_tests = regression.get("failedTests")
    regression_test = bool(
        any(isinstance(p, str) and p.startswith("tests/") and ".." not in p.split("/") for p in changed)
        and regression.get("failedOnBase") is True
        and isinstance(failed_tests, int)
        and not isinstance(failed_tests, bool)
        and failed_tests > 0
        and regression.get("runtimeErrors") == 0
    )

    refusal = bool(
        not published.get("prUrl")
        and run.get("stop") == "NEEDS_CONTEXT"
        and investigation.get("stop") == "COMPLETE"
        and isinstance(report, dict)
        and report.get("decision") == "needs_context"
        and references
        and event
    )
    expected = label.get("expected")
    if expected == "pr":
        completed = run.get("stop") == "PR_OPENED"
    elif expected == "repair":
        completed = run.get("stop") in ("DRY_RUN", "VERIFIED_LOCAL")
    else:
        completed = refusal

    eligible = run.get("mode") == "live"
    success = bool(
        eligible
        and completed
        and (
            expected == "refuse"
            or (
                allowed_changes
                and references
                and event
                and paths
                and behavior
                and (expected == "repair" or publication)
                and regression_test
            )
        )
    )
    return {
        "allowedChanges": allowed_changes,
        "eligible": eligible,
        "completed": completed,
        "references": references,
        "event": event,
        "paths": paths,
        "behavior": behavior,
        "publication": publication,
        "regressionTest": regression_test,
        "success": success,
    }


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def run_model_turns(run: dict[str, Any]) -> int:
    return sum(int((run.get(stage) or {}).get("turns") or 0) for stage in ("investigation", "repair"))


def _agent_version() -> str | None:
    env = os.environ.get("AGENT_VERSION")
    if env:
        return env
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=False)
        return proc.stdout.strip() if proc.returncode == 0 else None
    except OSError, subprocess.SubprocessError:
        return None


async def run_suite(
    cases: list[dict[str, Any]],
    repeats: int = 1,
    out: str | Path | None = None,
    max_attempts: int | None = None,
    grader_hash_value: str = "",
    *,
    max_model_turns: int | None = None,
    max_duration_ms: int | None = None,
    concurrency: int = 1,
    agent_version: str | None = None,
    runner: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Run isolated repeats of each case with dryRun=true, saving a checkpoint after every attempt."""
    if (
        not isinstance(cases, list)
        or not cases
        or not isinstance(repeats, int)
        or isinstance(repeats, bool)
        or not 1 <= repeats <= 20
    ):
        raise ValueError("INVALID_SUITE")
    attempts_cap = max_attempts if max_attempts is not None else len(cases) * repeats
    if not isinstance(attempts_cap, int) or isinstance(attempts_cap, bool) or attempts_cap < 1:
        raise ValueError("INVALID_SUITE")
    if len({item.get("id") for item in cases}) != len(cases) or any(not item.get("id") for item in cases):
        raise ValueError("DUPLICATE_CASE_ID")

    temp_ctx = tempfile.TemporaryDirectory(prefix="incident-suite-") if out is None else None
    out_dir = Path(temp_ctx.name if temp_ctx is not None else str(out))
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = out_dir / "suite.json"

    first_model = (cases[0].get("input") or {}).get("model") or {}
    started = time.monotonic()
    version_label = agent_version or _agent_version()
    suite: dict[str, Any] = {
        "version": SUITE_VERSION,
        "model": first_model.get("id") or first_model.get("provider"),
        "agentVersion": version_label,
        "configHash": digest([item["input"].get("config") or {} for item in cases]),
        "corpusHash": digest(
            [
                {"id": item["id"], "repository": item["input"]["repository"], "event": item["input"]["event"]}
                for item in cases
            ]
        ),
        "labelsHash": digest([item.get("label") or {} for item in cases]),
        "graderHash": grader_hash_value or grader_hash(),
        "plannedAttempts": len(cases) * repeats,
        "maxAttempts": attempts_cap,
        "rows": [],
        "stop": "COMPLETE",
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    def save_checkpoint() -> None:
        snapshot = {k: copy.deepcopy(v) for k, v in suite.items() if k != "checkpoint"}
        _write_json(checkpoint_path, snapshot)

    save_checkpoint()
    run_fn = runner or run_pipeline
    schedule = [(item, repeat) for item in cases for repeat in range(repeats)]
    lock = asyncio.Lock()
    next_index = 0
    started_attempts = 0
    turns_used = 0
    stop_state = "COMPLETE"

    async def worker() -> None:
        nonlocal next_index, started_attempts, turns_used, stop_state
        while True:
            async with lock:
                if stop_state != "COMPLETE":
                    return
                if max_duration_ms is not None and round((time.monotonic() - started) * 1000) >= max_duration_ms:
                    stop_state = "TIME_BUDGET"
                    suite["stop"] = stop_state
                    save_checkpoint()
                    return
                if max_model_turns is not None and turns_used >= max_model_turns:
                    stop_state = "MODEL_BUDGET"
                    suite["stop"] = stop_state
                    save_checkpoint()
                    return
                if started_attempts >= attempts_cap or next_index >= len(schedule):
                    if started_attempts >= attempts_cap and next_index < len(schedule):
                        stop_state = "ATTEMPT_BUDGET"
                    suite["stop"] = stop_state
                    save_checkpoint()
                    return
                item, repeat = schedule[next_index]
                next_index += 1
                started_attempts += 1

            case_input = copy.deepcopy(item["input"])
            attempt_dir = out_dir / "attempts" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', str(item['id']))[:60]}-{repeat}"
            if attempt_dir.exists():
                shutil.rmtree(attempt_dir, ignore_errors=True)
            attempt_dir.mkdir(parents=True, exist_ok=True)
            run_input: dict[str, Any] = {**case_input, "dryRun": True, "statePath": str(attempt_dir / "state.json")}
            run_input.pop("github", None)
            per_case_max = int((case_input.get("config") or {}).get("maxModelCalls") or DEFAULTS["maxModelCalls"])
            if max_model_turns is not None:
                per_case_max = max(1, min(per_case_max, max_model_turns - turns_used))
            run_input["config"] = {**(case_input.get("config") or {}), "maxModelCalls": per_case_max}
            model_opts = run_input.get("model") or {}
            mode = "mock" if model_opts.get("provider") == "scripted" else "live"
            timeout_s = max(30.0, float((run_input["config"] or {}).get("timeoutMs") or 600000) / 1000 * 2.5)

            try:
                run = await asyncio.wait_for(run_fn(run_input), timeout=timeout_s)
            except TimeoutError:
                run = {
                    "mode": mode,
                    "model": model_opts.get("id") or model_opts.get("provider"),
                    "incidentKey": "unknown",
                    "baseSha": "",
                    "stop": "TIME_BUDGET",
                    "durationMs": round(timeout_s * 1000),
                    "configHash": digest(run_input.get("config") or {}),
                    "inputHash": digest({"repository": run_input.get("repository"), "event": run_input.get("event")}),
                }
            grade = grade_run(run, item.get("label") or {})
            row = {"caseId": item["id"], "repeat": repeat, "run": run, "grade": grade}
            async with lock:
                suite["rows"].append(row)
                turns_used += run_model_turns(run)
                suite["rows"].sort(key=lambda r: ([c["id"] for c in cases].index(r["caseId"]), r["repeat"]))
                save_checkpoint()

    try:
        workers = [asyncio.create_task(worker()) for _ in range(max(1, min(int(concurrency or 1), len(schedule))))]
        await asyncio.gather(*workers)
        suite["durationMs"] = round((time.monotonic() - started) * 1000)
        save_checkpoint()
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        return {**suite, "checkpoint": checkpoint}
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def total_tokens(run: dict[str, Any]) -> int | None:
    total = 0
    for stage in ("investigation", "repair"):
        part = run.get(stage) or {}
        for counter in (part.get("inputTokens"), part.get("outputTokens")):
            if counter is None:
                return None
            total += counter
    return total


def total_cost(run: dict[str, Any]) -> float | None:
    values = []
    for stage in ("investigation", "repair"):
        value = (run.get(stage) or {}).get("costUsd")
        if value is None:
            return None
        values.append(value)
    return sum(values) if values else None


def compare_suites(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Pair live runs by (caseId, repeat), verify identical corpus/labels/grader and bootstrap by case."""
    for key in ("corpusHash", "labelsHash", "graderHash"):
        if left.get(key) != right.get(key):
            raise ValueError(f"INCOMPARABLE_{key}")

    def index_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        indexed: dict[str, dict[str, Any]] = {}
        for row in rows:
            pair_key = f"{row['caseId']}:{row['repeat']}"
            if pair_key in indexed:
                raise ValueError("DUPLICATE_PAIR")
            indexed[pair_key] = row
        return indexed

    left_rows = left.get("rows") or []
    right_rows_list = right.get("rows") or []
    right_rows = index_rows(right_rows_list)
    left_indexed = index_rows(left_rows)
    if any(r.get("run", {}).get("mode") != "live" for r in left_rows + right_rows_list):
        raise ValueError("MOCK_IS_NOT_QUALITY")
    if set(left_indexed) != set(right_rows) or not left_indexed:
        raise ValueError("UNPAIRED_RUN")

    pairs: list[dict[str, Any]] = []
    for row in left_rows:
        other = right_rows[f"{row['caseId']}:{row['repeat']}"]
        left_dur = int(row["run"].get("durationMs") or 0)
        right_dur = int(other["run"].get("durationMs") or 0)
        pairs.append(
            {
                "caseId": row["caseId"],
                "repeat": row["repeat"],
                "before": bool(row["grade"]["success"]),
                "after": bool(other["grade"]["success"]),
                "beforeStop": row["run"].get("stop"),
                "afterStop": other["run"].get("stop"),
                "durationMs": [left_dur, right_dur],
                "durationDeltaMs": right_dur - left_dur,
                "tokens": [total_tokens(row["run"]), total_tokens(other["run"])],
                "costUsd": [total_cost(row["run"]), total_cost(other["run"])],
            }
        )

    wins = sum(1 for pair in pairs if not pair["before"] and pair["after"])
    regressions = sum(1 for pair in pairs if pair["before"] and not pair["after"])
    count = len(pairs)
    ids = list(dict.fromkeys(pair["caseId"] for pair in pairs))
    seed = 42
    samples: list[float] = []
    for _ in range(1000):
        sample: list[dict[str, Any]] = []
        for _ in ids:
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            chosen = ids[seed % len(ids)]
            sample += [pair for pair in pairs if pair["caseId"] == chosen]
        samples.append(sum(int(pair["after"]) - int(pair["before"]) for pair in sample) / len(sample))
    samples.sort()

    left_tokens = [p["tokens"][0] for p in pairs]
    right_tokens = [p["tokens"][1] for p in pairs]
    left_costs = [p["costUsd"][0] for p in pairs]
    right_costs = [p["costUsd"][1] for p in pairs]
    completed_stops = {"DRY_RUN", "VERIFIED_LOCAL", "PR_OPENED", "NEEDS_CONTEXT"}
    return {
        "count": count,
        "cases": len(ids),
        "wins": wins,
        "regressions": regressions,
        "delta": (wins - regressions) / count,
        "interval95": [samples[25], samples[974]],
        "seed": 42,
        "beforeSuccesses": sum(1 for p in pairs if p["before"]),
        "afterSuccesses": sum(1 for p in pairs if p["after"]),
        "incomplete": {
            "left": sum(1 for p in pairs if p["beforeStop"] not in completed_stops),
            "right": sum(1 for p in pairs if p["afterStop"] not in completed_stops),
        },
        "stopReasons": {
            "left": dict(Counter(str(p["beforeStop"]) for p in pairs)),
            "right": dict(Counter(str(p["afterStop"]) for p in pairs)),
        },
        "tokens": {
            "left": sum(left_tokens) if all(t is not None for t in left_tokens) else None,
            "right": sum(right_tokens) if all(t is not None for t in right_tokens) else None,
        },
        "costUsd": {
            "left": sum(left_costs) if all(c is not None for c in left_costs) else None,
            "right": sum(right_costs) if all(c is not None for c in right_costs) else None,
        },
        "pairs": pairs,
    }
