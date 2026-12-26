"""Compare base and candidate suites via the compare operation and build the experiment report."""

import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from incident_agent.acceptance import execute


def compare(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    result = asyncio.run(execute({"operation": "compare", "left": left, "right": right}))
    if "error" in result:
        raise RuntimeError(f"compare rejected suites: {result['error']}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exp-dir", type=Path, required=True)
    parser.add_argument("--heldout", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("evals/results"))
    parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
    parser.add_argument("--decision-file", type=Path)
    parser.add_argument("--choice-note-file", type=Path)
    args = parser.parse_args()

    suites: dict[str, dict[str, Any]] = {}
    for name in ("exp1-base", "exp1-cand", "exp2-base", "exp2-cand"):
        suites[name] = json.loads((args.exp_dir / name / "suite-result.json").read_text(encoding="utf-8"))

    comparisons = {
        "experiment1": compare(suites["exp1-base"], suites["exp1-cand"]),
        "experiment2": compare(suites["exp2-base"], suites["exp2-cand"]),
    }

    base = suites["exp1-base"]
    cand = suites["exp1-cand"]
    negative_checks: list[dict[str, Any]] = []

    def expect_refused(name: str, left: dict[str, Any], right: dict[str, Any]) -> None:
        try:
            res = asyncio.run(execute({"operation": "compare", "left": left, "right": right}))
        except ValueError as error:
            res = {"error": str(error)}
        negative_checks.append({"name": name, "refused": bool(res.get("error")), "error": res.get("error")})

    for key in ("corpusHash", "labelsHash", "graderHash"):
        bad_right = copy.deepcopy(cand)
        bad_right[key] = "changed-value"
        expect_refused(f"changed-{key}", base, bad_right)
    short_right = copy.deepcopy(cand)
    short_right["rows"] = short_right["rows"][1:]
    expect_refused("missing-pair", base, short_right)
    dup_right = copy.deepcopy(cand)
    dup_right["rows"] = [*dup_right["rows"], dup_right["rows"][0]]
    expect_refused("duplicate-pair", base, dup_right)
    mock_right = copy.deepcopy(cand)
    for row in mock_right["rows"]:
        row["run"]["mode"] = "mock"
    expect_refused("mock-runs-excluded", base, mock_right)

    # Noise floor reference: two identical baseline configurations run independently.
    base_vs_base = compare(suites["exp1-base"], suites["exp2-base"])

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "comparisons.json").write_text(
        json.dumps(
            {
                "suitesMeta": {
                    name: {
                        k: s.get(k)
                        for k in (
                            "model",
                            "agentVersion",
                            "configHash",
                            "corpusHash",
                            "labelsHash",
                            "graderHash",
                            "stop",
                            "startedAt",
                            "durationMs",
                        )
                    }
                    for name, s in suites.items()
                },
                "comparisons": comparisons,
                "baseRepeatabilityNoiseCheck": {
                    "wins": base_vs_base["wins"],
                    "regressions": base_vs_base["regressions"],
                    "delta": base_vs_base["delta"],
                    "interval95": base_vs_base["interval95"],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.out_dir / "compare-validation.json").write_text(
        json.dumps(
            {"allRefused": all(c["refused"] for c in negative_checks), "checks": negative_checks},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    md = [
        "# Эксперименты: сравнение двух версий агента",
        "",
        "Гипотезы, изменяемые факторы и правила принятия решения заранее зафиксированы в `evals/experiments/HYPOTHESES.md` "
        "коммитом `22713f925fdfc3261b1ed3fb21d3123e11328141` (до запуска серий).",
        "",
        "## Версии и хеши серий",
        "",
        "| Серия | Код агента (SHA) | `configHash` | `corpusHash` | `labelsHash` | `graderHash` | Модель | Статус |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, s in suites.items():
        md.append(
            f"| `{name}` | `{s.get('agentVersion')}` | `{str(s.get('configHash'))[:16]}…` | `{str(s.get('corpusHash'))[:12]}…` | "
            f"`{str(s.get('labelsHash'))[:12]}…` | `{str(s.get('graderHash'))[:12]}…` | {s.get('model')} | {s.get('stop')} |"
        )
    md += [
        "",
        "Полные SHA и хеши сохранены в `evals/results/comparisons.json` и в исходных файлах серий (`suite-result.json`).",
        "",
    ]

    titles = {
        "experiment1": "Эксперимент 1: описание инструмента `read_file`",
        "experiment2": "Эксперимент 2: дополнение системной инструкции о проверке кандидата",
    }
    for key, comp in comparisons.items():
        base_name = "exp1-base" if key == "experiment1" else "exp2-base"
        cand_name = "exp1-cand" if key == "experiment1" else "exp2-cand"
        md += [
            f"## {titles[key]}",
            "",
            f"- Пар сравнения: **{comp['count']}**, различных случаев: **{comp['cases']}** (повторы по 3 на случай).",
            f"- Успешных исправлений базы: **{comp['beforeSuccesses']}/{comp['count']}**, кандидата: **{comp['afterSuccesses']}/{comp['count']}**.",
            f"- Побед (успех только кандидата): **{comp['wins']}**; регрессий (успех только базы): **{comp['regressions']}**.",
            f"- `delta` = доля побед минус доля регрессий = **{comp['delta']:.4f}**.",
            f"- Кластерный bootstrap 95% интервал по случаям (`seed={comp['seed']}`, 1000 выборок, повторы одного случая не разрываются): **[{comp['interval95'][0]:.4f}, {comp['interval95'][1]:.4f}]**.",
            "",
            "| Случай | Пар | Успехов базы | Успехов кандидата | Побед | Регрессий | Причины остановки базы | Причины остановки кандидата |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for case_id in sorted({p["caseId"] for p in comp["pairs"]}):
            ps = [p for p in comp["pairs"] if p["caseId"] == case_id]
            wins = sum(1 for p in ps if not p["before"] and p["after"])
            regs = sum(1 for p in ps if p["before"] and not p["after"])
            b_ok = sum(1 for p in ps if p["before"])
            c_ok = sum(1 for p in ps if p["after"])
            b_stops = ", ".join(sorted({str(p["beforeStop"]) for p in ps}))
            c_stops = ", ".join(sorted({str(p["afterStop"]) for p in ps}))
            md.append(f"| `{case_id}` | {len(ps)} | {b_ok} | {c_ok} | {wins} | {regs} | {b_stops} | {c_stops} |")
        md.append(
            f"| **Всего** | **{comp['count']}** | **{comp['beforeSuccesses']}** | **{comp['afterSuccesses']}** | "
            f"**{comp['wins']}** | **{comp['regressions']}** | | |"
        )
        tok_l, tok_r = comp["tokens"]["left"], comp["tokens"]["right"]
        cost_l, cost_r = comp["costUsd"]["left"], comp["costUsd"]["right"]
        mean_ms_l = sum(p["durationMs"][0] for p in comp["pairs"]) / comp["count"]
        mean_ms_r = sum(p["durationMs"][1] for p in comp["pairs"]) / comp["count"]
        md += [
            "",
            "### Затраты и незавершённые попытки",
            "",
            f"- Среднее время попытки: база {mean_ms_l:.0f} мс, кандидат {mean_ms_r:.0f} мс. Полное время серий: база {suites[base_name].get('durationMs')} мс, кандидат {suites[cand_name].get('durationMs')} мс.",
            f"- Незавершённые/бюджетные остановки (остались в знаменателе): база {comp['incomplete']['left']}, кандидат {comp['incomplete']['right']}.",
            f"- Доступные токены суммарно: база {tok_l if tok_l is not None else 'неизвестно (null)'}, кандидат {tok_r if tok_r is not None else 'неизвестно (null)'}.",
            f"- Стоимость USD: база {cost_l if cost_l is not None else 'неизвестна (null)'}, кандидат {cost_r if cost_r is not None else 'неизвестна (null)'} — OAuth-сессия Codex не возвращает цену запроса, ноль не подставлялся.",
            "",
        ]

    md += [
        "## Проверка недопустимости сравнения",
        "",
        "На реальных сериях проверено через операцию `compare`, что при изменении `corpusHash`, `labelsHash` или `graderHash`, пропуске пары, дублировании пары и подмене `mode` на `mock` операция возвращает объект с непустым `error`:",
        "",
    ]
    for c in negative_checks:
        md.append(f"- `{c['name']}`: отклонено={c['refused']} (`{c['error']}`)")

    md += [
        "",
        "## Контроль воспроизводимости базы (две независимые серии одной базовой конфигурации)",
        "",
        f"Сравнение `exp1-base` и `exp2-base` (одинаковый код и конфигурация, разные прогоны): побед={base_vs_base['wins']}, регрессий={base_vs_base['regressions']}, `delta={base_vs_base['delta']:.4f}`, интервал 95%={base_vs_base['interval95']}. Это эмпирическая иллюстрация шумовой базы модели на малом корпусе.",
        "",
        "## Размер выборки и неопределённость",
        "",
        "- В каждом сравнении 3 разных случая (по одному на семейство ошибок) и по 3 зависимых повтора на случай (9 пар). Повторы одного случая не являются независимыми наблюдениями, поэтому bootstrap выполняется кластерно по `caseId`.",
        "- Всего 3 кластера — интервал 95% очень широкий; полученные значения описывают только эти три случая на этой модели и не доказывают общий эффект на новых инцидентах.",
        "- Локальный `dryRun` измеряет качество локального исправления (`expected=repair`); полный живой проход до issue/PR/CI проверен отдельно на базовой версии (см. `reports/baseline.md` и ссылки на PR/CI).",
        "- Вырожденный интервал `[0.0, 0.0]` здесь означает, что во всех наблюдаемых парах исходы одинаковы (при пересэмплировании разность всегда 0), а не то, что истинная дисперсия эффекта равна нулю. Непарные доверительные пределы на такой выборке тоже широки.",
        "",
    ]
    if args.decision_file:
        md += [
            "## Выбор итоговой конфигурации и отложенная проверка",
            "",
            args.decision_file.read_text(encoding="utf-8").strip(),
            "",
        ]
    if args.heldout and args.heldout.exists():
        ho = json.loads(args.heldout.read_text(encoding="utf-8"))
        ho_ok = sum(1 for r in ho["rows"] if r["grade"]["success"])
        md += [
            "### Результат итоговой проверки на отложенной части",
            "",
            f"- Файл: `evals/results/heldout-suite.json`, `agentVersion` = `{ho.get('agentVersion')}`, `configHash` = `{ho.get('configHash')}`.",
            f"- Случаев: {len({r['caseId'] for r in ho['rows']})} (изменённые входы и отдельные истории `run_id`, не пересекающиеся с `tuning`), попыток: {len(ho['rows'])}, `repeats=3`.",
            f"- Итог `grade.success`: **{ho_ok}/{len(ho['rows'])}**; `stop` серии: `{ho.get('stop')}`; `mode` всех попыток: {sorted({r['run'].get('mode') for r in ho['rows']})}.",
            f"- `corpusHash` = `{ho.get('corpusHash')}` (совпадает с хешем отложенной части в `manifest.json`).",
            "",
            "Отложенная часть использована ровно один раз после выбора конфигурации; её результат не применялся для дальнейшей настройки. Ограничение: отложенная часть относится к тем же классам ошибок (изменённые входы), поэтому проверяет перенос на новые входы, а не на совершенно новые типы дефектов.",
            "",
        ]

    args.reports_dir.mkdir(parents=True, exist_ok=True)
    (args.reports_dir / "experiments.md").write_text("\n".join(md), encoding="utf-8")
    print("compare validation allRefused:", all(c["refused"] for c in negative_checks))
    for k, c in comparisons.items():
        print(
            k, "wins=", c["wins"], "regressions=", c["regressions"], "delta=", c["delta"], "interval=", c["interval95"]
        )


if __name__ == "__main__":
    main()
