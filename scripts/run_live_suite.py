"""Run a live eval suite for a specific agent code snapshot (restorable commit) and config."""

import argparse
import asyncio
import importlib.util
import json
import sys
from pathlib import Path

MAIN_REPO = Path(__file__).resolve().parents[1]


def load_harness(snapshot_dir: Path) -> tuple[object, object]:
    sys.path.insert(0, str(snapshot_dir.resolve()))
    import incident_agent

    pkg_dir = Path(incident_agent.__file__).resolve().parent
    expected_pkg = (snapshot_dir / "incident_agent").resolve()
    if pkg_dir != expected_pkg:
        raise RuntimeError(f"Snapshot import mismatch: {pkg_dir} != {expected_pkg}")

    from incident_agent import pipeline as snapshot_pipeline

    if Path(snapshot_pipeline.__file__).resolve().parent != expected_pkg:
        raise RuntimeError("Snapshot pipeline was not loaded from snapshot")

    spec = importlib.util.spec_from_file_location("incident_agent.evals", MAIN_REPO / "incident_agent" / "evals.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load evals harness")
    evals_mod = importlib.util.module_from_spec(spec)
    sys.modules["incident_agent.evals"] = evals_mod
    spec.loader.exec_module(evals_mod)
    return evals_mod, snapshot_pipeline


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path, default=MAIN_REPO)
    parser.add_argument("--agent-version", required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--max-attempts", type=int)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--config-json", default="{}")
    parser.add_argument("--model-json")
    parser.add_argument("--case-ids")
    args = parser.parse_args()

    evals_mod, snapshot_pipeline = load_harness(args.snapshot_dir)
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.case_ids:
        wanted = set(args.case_ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    extra_config = json.loads(args.config_json)
    model_override = json.loads(args.model_json) if args.model_json else None
    for case in cases:
        if extra_config:
            case["input"]["config"] = {**(case["input"].get("config") or {}), **extra_config}
        if model_override:
            case["input"]["model"] = model_override

    result = asyncio.run(
        evals_mod.run_suite(
            cases,
            repeats=args.repeats,
            out=args.out,
            max_attempts=args.max_attempts,
            concurrency=args.concurrency,
            agent_version=args.agent_version,
            runner=snapshot_pipeline.run_pipeline,
        )
    )
    (args.out / "suite-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    successes = sum(1 for row in result["rows"] if row["grade"]["success"])
    print(
        json.dumps(
            {
                "agentVersion": args.agent_version,
                "out": str(args.out),
                "stop": result["stop"],
                "rows": len(result["rows"]),
                "successes": successes,
                "corpusHash": result["corpusHash"],
                "labelsHash": result["labelsHash"],
                "graderHash": result["graderHash"],
                "configHash": result["configHash"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
