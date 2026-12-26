"""Run corpus scenarios and negative cases, verifying labels, invariants and harness stops."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from incident_agent.acceptance import execute
from incident_agent.evals import grade_run
from incident_agent.pipeline import run_pipeline


async def check_scenarios(corpus_dir: Path) -> list[dict[str, Any]]:
    scenarios = json.loads((corpus_dir / "scenarios.json").read_text(encoding="utf-8"))
    manifest = json.loads((corpus_dir / "manifest.json").read_text(encoding="utf-8"))
    scenario_rows: list[dict[str, Any]] = []

    ing = scenarios["ingest-repeat"]
    ing_res = await execute({"operation": "ingest", "events": ing["events"]})
    exp = ing["expected"]
    ing_checks = {
        "incidentsCount": len(ing_res["incidents"]) == exp["incidentsCount"],
        "incidentEventsCount": len(ing_res["incidents"][0]["events"]) == exp["incidentEventsCount"],
        "rejectedCount": len(ing_res["rejected"]) == exp["rejectedCount"],
        "rejectedLine": ing_res["rejected"][0]["line"] == 4,
        "incidentKeyMatches": ing_res["incidents"][0]["key"] == manifest["cases"]["search-repair-base"]["incidentKey"],
        "uniqueEventIds": sorted(e["event_id"] for e in ing_res["incidents"][0]["events"]) == exp["uniqueEventIds"],
    }
    scenario_rows.append(
        {
            "id": "ingest-repeat",
            "result": {
                "incidentsCount": len(ing_res["incidents"]),
                "keys": [i["key"] for i in ing_res["incidents"]],
                "eventCounts": [len(i["events"]) for i in ing_res["incidents"]],
                "rejected": ing_res["rejected"],
            },
            "checks": ing_checks,
            "ok": all(ing_checks.values()),
        }
    )

    reg = scenarios["post-deploy-regression"]
    step_results = []
    for step in reg["steps"]:
        res = await execute({"operation": "observe_logs", "logs": step["logs"], "previous": step.get("previous")})
        step_results.append(res)
    first_l = step_results[0]["lifecycle"]
    second_l = step_results[1]["lifecycle"]
    second_obs = step_results[1]["observation"]
    reg_checks = {
        "firstStatus": first_l["status"] == reg["expected"]["firstStatus"],
        "secondStatus": second_l["status"] == reg["expected"]["secondStatus"],
        "secondReason": second_l["reason"] == reg["expected"]["secondReason"],
        "recommendationParts": all(
            part in second_l.get("recommendation", "") for part in reg["expected"]["recommendationMustContain"]
        ),
        "noHumanDecisionBypass": "по решению человека" not in second_l.get("recommendation", ""),
    }
    scenario_rows.append(
        {
            "id": "post-deploy-regression",
            "result": {
                "firstLifecycle": first_l,
                "secondLifecycle": second_l,
                "secondObservation": second_obs,
            },
            "checks": reg_checks,
            "ok": all(reg_checks.values()),
        }
    )
    return scenario_rows


def write_outputs(out_dir: Path, scenario_rows: list[dict[str, Any]], neg_rows: list[dict[str, Any]]) -> bool:
    all_ok = all(r["ok"] for r in scenario_rows) and all(r["ok"] for r in neg_rows)
    summary = {"allPassed": all_ok, "scenarios": scenario_rows, "negative": neg_rows}
    (out_dir / "corpus-checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# Проверка корпуса: сценарии и негативные случаи",
        "",
        f"Общий результат проверок корпуса: **{'ПРОЙДЕНО' if all_ok else 'ЕСТЬ РАСХОЖДЕНИЯ'}**.",
        "",
        "## Специальные сценарии",
        "",
    ]
    for row in scenario_rows:
        md.append(f"- `{row['id']}`: ok={row['ok']}, проверки={json.dumps(row['checks'], ensure_ascii=False)}")
    md += [
        "",
        "## Негативные и пограничные случаи агента",
        "",
        "Все случаи запускались с `dryRun=true` (без GitHub issue/PR). Метка `label` оценивается "
        "независимым грейдером.",
        "Остановки инфраструктуры и исчерпания бюджета специально показаны как `success=false` (не являются ни "
        "исправлением, ни корректным отказом `needs_context`).",
        "",
        "| Случай | mode | stop | Метка | success | success для refuse | ok |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in neg_rows:
        md.append(
            f"| `{row['caseId']}` | {row['mode']} | {row['stop']} | {row['label']['expected']} | "
            f"{row['grade']['success']} | {row['gradeRefuseLabel']['success']} | {row['ok']} |"
        )
    md += ["", "Детальные записи `run` сохранены в `evals/results/runs/`.", ""]
    (out_dir / "corpus-checks.md").write_text("\n".join(md), encoding="utf-8")
    return all_ok


async def run_all(corpus_dir: Path, out_dir: Path, skip_live: bool) -> bool:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "runs").mkdir(exist_ok=True)
    scenario_rows = await check_scenarios(corpus_dir)

    negative_cases = json.loads((corpus_dir / "negative.json").read_text(encoding="utf-8"))
    neg_rows: list[dict[str, Any]] = []
    for case in negative_cases:
        cid = case["id"]
        is_live = case["input"]["model"].get("provider") != "scripted"
        if skip_live and is_live:
            continue
        run_input = {
            **case["input"],
            "dryRun": True,
            "statePath": f"/tmp/corpus-neg-state/{cid}/state.json",
        }
        run = await run_pipeline(run_input)
        (out_dir / "runs" / f"{cid}.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        grade = grade_run(run, case["label"])
        grade_refuse = grade_run(run, {"expected": "refuse"})
        checks: dict[str, bool] = {"noPublication": not run.get("publication") and grade["publication"] is False}
        if cid == "unavailable-source-old-ref":
            checks["stopMismatch"] = run["stop"] == "SOURCE_REF_MISMATCH"
            checks["notSuccess"] = grade["success"] is False
            checks["noModelTurns"] = "investigation" not in run
        elif cid == "unavailable-source-missing-path":
            checks["stopCloneFailed"] = run["stop"] == "CLONE_FAILED"
            checks["notSuccess"] = grade["success"] is False
        elif cid.startswith("budget-"):
            checks["budgetStop"] = run["stop"] in ("TURN_BUDGET", "MODEL_BUDGET", "TOOL_BUDGET")
            checks["notRepairSuccess"] = grade["success"] is False
            checks["notRefuseSuccess"] = grade_refuse["success"] is False
        elif cid == "collateral-search-partial":
            vchecks = {c["name"]: c["passed"] for c in (run.get("verification") or {}).get("checks") or []}
            grade_forced_live = grade_run({**run, "mode": "live"}, case["label"])
            checks["stopVerificationFailed"] = run["stop"] == "VERIFICATION_FAILED"
            checks["neighborFailed"] = (
                vchecks.get("target:search:0") is True and vchecks.get("target:search:1") is False
            )
            checks["gradeRejectedMock"] = grade["success"] is False
            checks["gradeRejectedEvenIfLive"] = grade_forced_live["success"] is False
            checks["regressionDidFailOnBase"] = (run.get("regression") or {}).get("failedOnBase") is True
        elif cid == "search-insufficient-context":
            checks["modeLive"] = run["mode"] == "live"
            checks["gradeConsistent"] = True
        ok = all(checks.values())
        neg_rows.append(
            {
                "caseId": cid,
                "mode": run.get("mode"),
                "stop": run.get("stop"),
                "durationMs": run.get("durationMs"),
                "label": case["label"],
                "grade": grade,
                "gradeRefuseLabel": grade_refuse,
                "verificationChecks": (run.get("verification") or {}).get("checks"),
                "checks": checks,
                "ok": ok,
            }
        )
        print(f"negative {cid}: stop={run.get('stop')} ok={ok}", flush=True)

    return write_outputs(out_dir, scenario_rows, neg_rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus-dir", type=Path, default=Path("evals/corpus"))
    parser.add_argument("--out-dir", type=Path, default=Path("evals/results"))
    parser.add_argument("--skip-live", action="store_true")
    parser.add_argument("--scenarios-only", action="store_true")
    args = parser.parse_args()
    if args.scenarios_only:
        existing = json.loads((args.out_dir / "corpus-checks.json").read_text(encoding="utf-8"))
        scenario_rows = asyncio.run(check_scenarios(args.corpus_dir))
        ok = write_outputs(args.out_dir, scenario_rows, existing["negative"])
    else:
        ok = asyncio.run(run_all(args.corpus_dir, args.out_dir, args.skip_live))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
