import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest

import incident_agent.evals as evals_module
from incident_agent.evals import compare_suites, grade_run, run_suite
from incident_agent.judge import calibrate, judge

COMMIT = "c" * 40
PUB_COMMIT = "p" * 40
TREE = "t" * 40


def good_run(mode: str = "live") -> dict[str, Any]:
    report = {
        "incidentKey": "inc-1",
        "title": "Fix search query contract",
        "facts": [{"claim": "Client sends query parameter, server reads q.", "refs": ["event:e1", "src1"]}],
        "hypotheses": [{"claim": "Parameter names differ.", "refs": ["src1"], "check": "Verify client URL."}],
        "questions": [],
        "action": "Align parameter name.",
    }
    repair_report = {
        **report,
        "facts": [{"claim": "Applied fix and regression test.", "refs": ["event:e1", "src1"]}],
    }
    return {
        "mode": mode,
        "model": "test-model",
        "incidentKey": "inc-1",
        "stop": "PR_OPENED",
        "baseSha": "b" * 40,
        "localCommitSha": COMMIT,
        "commitSha": PUB_COMMIT,
        "treeSha": TREE,
        "durationMs": 1200,
        "investigation": {
            "stop": "COMPLETE",
            "report": report,
            "evidence": [
                {"id": "event:e1", "kind": "event", "value": {"event_id": "e1"}},
                {"id": "src1", "kind": "source", "value": {"path": "public/api.js"}},
            ],
            "inputTokens": 100,
            "outputTokens": 50,
            "turns": 3,
            "costUsd": None,
        },
        "repair": {
            "stop": "COMPLETE",
            "report": repair_report,
            "evidence": [],
            "inputTokens": 200,
            "outputTokens": 80,
            "turns": 4,
            "costUsd": None,
        },
        "baselineChecks": {"passed": True, "output": "ok"},
        "baseline": {"passed": False, "targetPassed": False, "controlsPassed": True, "errors": 3, "successes": 0},
        "regression": {"failedOnBase": True, "failedTests": 1, "runtimeErrors": 0, "output": "failed"},
        "checks": {"passed": True, "output": "ok"},
        "verification": {
            "passed": True,
            "targetPassed": True,
            "controlsPassed": True,
            "release": COMMIT,
            "checks": [
                {"name": "target:search:0", "status": 200, "passed": True},
                {"name": "control:cart", "status": 200, "passed": True},
            ],
        },
        "changedFiles": {"public/api.js": "fixed", "tests/search.test.ts": "test"},
        "publication": {
            "issueUrl": "https://github.com/star-over/incident-lab/issues/10",
            "issueNumber": 10,
            "prUrl": "https://github.com/star-over/incident-lab/pull/11",
            "prNumber": 11,
            "ciStatus": "success",
            "ciUrl": "https://github.com/star-over/incident-lab/actions/runs/1",
            "commitSha": PUB_COMMIT,
            "treeSha": TREE,
        },
    }


def test_grade_accepts_live_pr_and_rejects_mock() -> None:
    label = {"expected": "pr", "requiredPaths": ["public/api.js"], "requiredEventId": "e1"}
    result = grade_run(good_run(), label)
    assert all(result.values())
    mocked = grade_run(good_run("mock"), label)
    assert mocked["eligible"] is False and mocked["success"] is False


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(verification={**r["verification"], "passed": False}),
        lambda r: r.update(verification={**r["verification"], "controlsPassed": False}),
        lambda r: r.update(verification={**r["verification"], "checks": [{"name": "control:cart", "passed": False}]}),
        lambda r: r.update(localCommitSha="other"),
        lambda r: r.update(publication={**r["publication"], "ciStatus": "pending"}),
        lambda r: r.update(publication={**r["publication"], "treeSha": "wrong"}),
        lambda r: r.update(regression={"failedOnBase": False, "failedTests": 0, "runtimeErrors": 0}),
        lambda r: r.update(changedFiles={"tests/empty.test.ts": "always passes"}),
        lambda r: r.update(changedFiles={}),
        lambda r: r["changedFiles"].update({"src/../.github/workflows/ci.yml": "skip"}),
        lambda r: r["changedFiles"].update({"src/telemetry.ts": "disabled"}),
        lambda r: r["investigation"]["report"]["facts"][0].update(refs=["https://fabricated.example"]),
        lambda r: r.update(publication=None, stop="VERIFIED_LOCAL"),
        lambda r: r.update(stop="TURN_BUDGET"),
        lambda r: r["verification"].update(release="unverified"),
    ],
)
def test_grade_rejects_corrupted_runs(mutate: Any) -> None:
    run = copy.deepcopy(good_run())
    mutate(run)
    graded = grade_run(run, {"expected": "pr", "requiredEventId": "e1"})
    assert graded["success"] is False


def test_grade_refusal_requires_needs_context_and_not_budget() -> None:
    run = good_run()
    run["stop"] = "NEEDS_CONTEXT"
    run["publication"] = None
    run["changedFiles"] = {}
    run["investigation"]["report"]["decision"] = "needs_context"
    label = {"expected": "refuse"}
    assert grade_run(run, label)["success"] is True
    run["stop"] = "TURN_BUDGET"
    assert grade_run(run, label)["success"] is False
    run["stop"] = "NEEDS_CONTEXT"
    run["investigation"]["stop"] = "TURN_BUDGET"
    assert grade_run(run, label)["success"] is False


def test_local_repair_label_needs_no_publication() -> None:
    run = good_run()
    run["stop"] = "DRY_RUN"
    run.pop("publication")
    assert grade_run(run, {"expected": "repair"})["success"] is True
    assert grade_run(run, {"expected": "pr"})["success"] is False


def test_suite_checkpoints_and_budgets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_pipeline(run_input: dict[str, Any]) -> dict[str, Any]:
        calls.append(run_input)
        assert run_input["dryRun"] is True
        assert "github" not in run_input
        assert "label" not in run_input
        state = Path(run_input["statePath"])
        assert not state.exists()
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{}", encoding="utf-8")
        return {**good_run("mock"), "stop": "DRY_RUN", "publication": None}

    monkeypatch.setattr(evals_module, "run_pipeline", fake_pipeline)
    cases = [
        {
            "id": "c1",
            "input": {
                "repository": {"files": {"a": "b"}},
                "event": {"event_id": "e1"},
                "model": {"provider": "scripted"},
                "github": {"repository": "x/y"},
            },
            "label": {"expected": "repair"},
        }
    ]
    result = asyncio.run(run_suite(cases, repeats=2, out=tmp_path, max_attempts=1))
    assert result["stop"] == "ATTEMPT_BUDGET"
    assert len(result["rows"]) == 1
    assert result["rows"][0]["grade"]["eligible"] is False
    assert len(result["checkpoint"]["rows"]) == 1
    saved = json.loads((tmp_path / "suite.json").read_text(encoding="utf-8"))
    assert saved["stop"] == "ATTEMPT_BUDGET" and len(saved["rows"]) == 1
    assert "checkpoint" not in saved
    state_file = Path(calls[0]["statePath"])
    assert state_file.name == "state.json" and state_file.parent.name.endswith("-0")

    calls.clear()
    budget_time = asyncio.run(run_suite(cases, repeats=2, out=tmp_path / "time", max_duration_ms=0))
    assert budget_time["stop"] == "TIME_BUDGET" and budget_time["rows"] == []

    budget_turns = asyncio.run(run_suite(cases, repeats=2, out=tmp_path / "turns", max_model_turns=5))
    assert budget_turns["stop"] == "MODEL_BUDGET"
    assert len(budget_turns["rows"]) == 1


def make_suite(successes: list[bool], mode: str = "live", grader: str = "g1") -> dict[str, Any]:
    rows = []
    for repeat, ok in enumerate(successes):
        run = good_run(mode)
        rows.append(
            {
                "caseId": "search",
                "repeat": repeat,
                "run": run,
                "grade": grade_run(run if ok else {**run, "stop": "CHECKS_FAILED"}, {"expected": "pr"}),
            }
        )
    return {
        "version": "incident-evals-v2",
        "model": "m",
        "configHash": "cfg",
        "corpusHash": "corpus",
        "labelsHash": "labels",
        "graderHash": grader,
        "rows": rows,
        "stop": "COMPLETE",
    }


def test_compare_pairs_and_validates_inputs() -> None:
    left = make_suite([True, True, False])
    right = make_suite([True, False, True])
    result = compare_suites(left, right)
    assert result["count"] == 3 and result["cases"] == 1
    assert result["wins"] == 1 and result["regressions"] == 1 and result["delta"] == 0
    assert result["pairs"][0]["tokens"] == [430, 430]
    assert result["costUsd"]["left"] is None

    for change in (
        {"graderHash": "other"},
        {"corpusHash": "other"},
        {"labelsHash": "other"},
        {"rows": right["rows"][:1]},
        {"rows": [*right["rows"], right["rows"][0]]},
        {"rows": [{**row, "run": {**row["run"], "mode": "mock"}} for row in right["rows"]]},
    ):
        with pytest.raises(ValueError):
            compare_suites(left, {**right, **change})


def test_judge_refuses_scripted_model() -> None:
    with pytest.raises(ValueError, match="MOCK_IS_NOT_JUDGE"):
        asyncio.run(judge(good_run(), {"provider": "scripted", "replies": []}))


def test_calibrate_counts_false_support_and_abstentions() -> None:
    result = calibrate(
        [
            {"human": "unsupported", "predicted": "supported"},
            {"human": "supported", "predicted": "supported"},
            {"human": "supported", "predicted": "uncertain"},
        ]
    )
    assert result == {
        "count": 3,
        "abstentions": 1,
        "agreement": 1 / 3,
        "falseSupport": 1,
        "falseRejection": 0,
    }
    with pytest.raises(ValueError):
        calibrate([])
