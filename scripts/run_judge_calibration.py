"""Two-stage judge calibration: prepare blind sample cards, then run live judge after human labels exist."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from incident_agent.acceptance import execute
from incident_agent.judge import RUBRIC, RUBRIC_VERSION


def compact_card(sample_id: str, run: dict[str, Any]) -> dict[str, Any]:
    inv = run.get("investigation") or {}
    report = inv.get("report") or {}
    evidence_ids = [item.get("id") for item in inv.get("evidence") or []]
    trace_summary = [
        {
            "name": t.get("name"),
            "ok": (t.get("result") or {}).get("ok"),
            "error": (t.get("result") or {}).get("error"),
        }
        for t in (inv.get("trace") or [])[:40]
    ]
    return {
        "sampleId": sample_id,
        "mode": run.get("mode"),
        "stop": run.get("stop"),
        "invStop": inv.get("stop"),
        "validationErrors": inv.get("validationErrors"),
        "title": report.get("title"),
        "facts": report.get("facts"),
        "hypotheses": report.get("hypotheses"),
        "decision": report.get("decision", "repair"),
        "evidenceIds": evidence_ids,
        "evidenceCount": len(evidence_ids),
        "traceSummary": trace_summary,
        "harnessBehavior": {
            "regressionFailedOnBase": (run.get("regression") or {}).get("failedOnBase"),
            "checksPassed": (run.get("checks") or {}).get("passed"),
            "verificationPassed": (run.get("verification") or {}).get("passed"),
            "controlsPassed": (run.get("verification") or {}).get("controlsPassed"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["prepare", "run"], required=True)
    parser.add_argument("--dir", type=Path, default=Path("evals/judge"))
    parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
    parser.add_argument("--runs", nargs="*")
    parser.add_argument("--model-json", default='{"provider":"codex","id":"gpt-6.3-astra"}')
    parser.add_argument("--decision-file", type=Path)
    args = parser.parse_args()

    if args.stage == "prepare":
        if not args.runs:
            parser.error("--runs is required for prepare")
        samples_dir = args.dir / "samples"
        samples_dir.mkdir(parents=True, exist_ok=True)
        cards = []
        for idx, path_str in enumerate(args.runs, start=1):
            sid = f"S{idx:02d}"
            run = json.loads(Path(path_str).read_text(encoding="utf-8"))
            (samples_dir / f"{sid}.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
            cards.append(compact_card(sid, run))
        (args.dir / "review-cards.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
        template = {c["sampleId"]: {"verdict": "", "reason": ""} for c in cards}
        target = args.dir / "human-labels.json"
        if not target.exists():
            target.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"prepared {len(cards)} blind review cards in {args.dir / 'review-cards.json'}")
        return

    human = json.loads((args.dir / "human-labels.json").read_text(encoding="utf-8"))
    model_options = json.loads(args.model_json)
    sample_files = sorted((args.dir / "samples").glob("S*.json"))
    missing = [
        p.stem
        for p in sample_files
        if human.get(p.stem, {}).get("verdict") not in ("supported", "unsupported", "uncertain")
    ]
    if missing:
        raise RuntimeError(f"Human labels missing or invalid for: {missing}")

    judgments = []
    rows = []
    table = []
    for path in sample_files:
        sid = path.stem
        run = json.loads(path.read_text(encoding="utf-8"))
        j = asyncio.run(execute({"operation": "judge", "run": run, "model": model_options}))
        if "error" in j:
            raise RuntimeError(f"Judge failed on {sid}: {j}")
        judgments.append(j)
        rows.append({"human": human[sid]["verdict"], "predicted": j["verdict"]})
        table.append({"sampleId": sid, "human": human[sid], "judge": j, "stop": run.get("stop")})
        print(f"{sid}: human={human[sid]['verdict']} judge={j['verdict']}", flush=True)

    metrics = asyncio.run(execute({"operation": "calibrate", "rows": rows}))
    if "error" in metrics:
        raise RuntimeError(f"Calibrate failed: {metrics}")
    metrics["abstentionRate"] = metrics["abstentions"] / metrics["count"]

    payload = {
        "rubricVersion": RUBRIC_VERSION,
        "rubricHash": judgments[0]["rubricHash"],
        "rubric": RUBRIC,
        "model": judgments[0]["model"],
        "judgeRole": "advisory",
        "blindHumanLabelsFile": str(args.dir / "human-labels.json"),
        "metrics": metrics,
        "rows": rows,
        "table": table,
    }
    (args.dir / "calibration-results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    args.reports_dir.mkdir(parents=True, exist_ok=True)
    md = [
        "# Калибровка модельного судьи на ручной разметке",
        "",
        f"- Модель судьи: `{payload['model']}` (живой провайдер; `scripted` отклоняется кодом `MOCK_IS_NOT_JUDGE`).",
        f"- Версия рубрики: `{RUBRIC_VERSION}`, `rubricHash` = `{payload['rubricHash']}`.",
        "- Роль судьи: только `advisory` (вспомогательная). Судья не заменяет независимый поведенческий грейдер "
        "и не меняет `grade.success`.",
        "- Метод: ручные оценки (`human-labels.json`) записаны по карточкам `review-cards.json` до запуска "
        "модельного судьи, чтобы исключить подгонку разметки под ответы модели.",
        "",
        "## Рубрика",
        "",
        "```text",
        RUBRIC,
        "```",
        "",
        "## Метрики",
        "",
        f"- `count` = {metrics['count']} (все строки в знаменателе, неопределённые не исключены).",
        f"- `abstentions` = {metrics['abstentions']} (`predicted=uncertain`), доля воздержаний "
        f"`abstentionRate` = {metrics['abstentionRate']:.3f}.",
        f"- `agreement` (доля точного совпадения verdict) = {metrics['agreement']:.4f}.",
        f"- `falseSupport` (судья `supported`, человек `unsupported`) = {metrics['falseSupport']}.",
        f"- `falseRejection` (судья `unsupported`, человек `supported`) = {metrics['falseRejection']}.",
        "",
        "## Сопоставление ручных и модельных оценок",
        "",
        "| Образец | Исход run | Человек | Оценка человека | Судья | Причина судьи |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for t in table:
        md.append(
            f"| `{t['sampleId']}` | {t['stop']} | {t['human']['verdict']} | {t['human']['reason']} | "
            f"{t['judge']['verdict']} | {t['judge']['reason'].replace('|', '/')} |"
        )
    md.append("")
    if args.decision_file:
        md += ["## Решение о применимости судьи", "", args.decision_file.read_text(encoding="utf-8").strip(), ""]
    (args.reports_dir / "judge-calibration.md").write_text("\n".join(md), encoding="utf-8")
    print("calibration metrics:", json.dumps(metrics))


if __name__ == "__main__":
    main()
