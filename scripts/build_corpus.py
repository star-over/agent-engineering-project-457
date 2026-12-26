"""Build the frozen incident corpus, separate labels and corpus manifest from real Sentry SDK events."""

import argparse
import copy
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from incident_agent.evals import grader_hash
from incident_agent.events import digest, incident_key
from incident_agent.lifecycle import assess_lifecycle
from incident_agent.observation import observe_logs

APP_URL = "https://github.com/star-over/incident-lab"
BASE_SHA = "f8fd259134bd2a25b5b281cfe7bfd826828c49fd"
MODEL_OPTIONS = {"provider": "codex", "id": "gpt-6.3-astra"}


def script_call(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"id": f"script-{name}-{digest([name, args])[:10]}", "name": name, "arguments": args or {}}


def model_input(
    event: dict[str, Any], config: dict[str, Any] | None = None, model: dict[str, Any] | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "repository": {"url": APP_URL, "ref": BASE_SHA},
        "event": copy.deepcopy(event),
        "model": copy.deepcopy(model or MODEL_OPTIONS),
    }
    if config:
        result["config"] = config
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("evals"))
    args = parser.parse_args()

    raw_events = [json.loads(line) for line in args.events.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_id = {e["event_id"]: e for e in raw_events}
    events = list(by_id.values())
    event_ids = {e["event_id"] for e in events}
    assert len(events) == len(event_ids)

    def find(run_id: str, route: str) -> dict[str, Any]:
        return next(e for e in events if e["tags"]["run_id"] == run_id and e["tags"]["route"] == route)

    search_ev = find("corpus2-base-01", "/api/search")
    cart_ev = find("corpus2-base-01", "/api/cart")
    order_ev = find("corpus2-base-01", "/api/orders")
    search_ev_h2 = find("corpus2-base-02", "/api/search")

    sparse = copy.deepcopy(search_ev)
    sparse_frames = (sparse["exception"]["values"][-1].get("stacktrace") or {}).get("frames") or []
    outer = [f for f in sparse_frames if f.get("filename", "").endswith("src/server.ts")][-1:]
    sparse["exception"]["values"][-1]["stacktrace"]["frames"] = copy.deepcopy(outer)
    sparse["exception"]["values"][-1]["value"] = "Unhandled HTTP 500"
    sparse["event_id"] = digest({"derivedFrom": search_ev["event_id"], "kind": "sparse-stack"})[:32]
    sparse["tags"] = {**sparse["tags"], "case_note": "derived_sparse_stack"}

    collateral_api = (
        "export function searchUrl(term) {\n"
        '  const key = term.toLowerCase() === "книга" ? "q" : "query";\n'
        "  return `/api/search?${key}=${encodeURIComponent(term)}`;\n"
        "}\n"
    )
    collateral_test = (
        'import { expect, test } from "vitest";\n'
        'import { searchUrl } from "../public/api.js";\n\n'
        'test("client search url uses q for lowercase query", () => {\n'
        '  expect(searchUrl("книга")).toBe("/api/search?q=%D0%BA%D0%BD%D0%B8%D0%B3%D0%B0");\n'
        "});\n"
    )
    coll_report = {
        "incidentKey": incident_key(search_ev_h2),
        "title": "Repair search parameter for catalog lookup",
        "facts": [
            {
                "claim": "Search route failed with missing q parameter; applied candidate fix and verified.",
                "refs": [f"event:{search_ev_h2['event_id']}"],
            }
        ],
        "hypotheses": [
            {
                "claim": "Client parameter name mismatch caused HTTP 500.",
                "refs": [f"event:{search_ev_h2['event_id']}"],
                "check": "Run client URL through searchProducts.",
            }
        ],
        "questions": [],
        "action": "Apply client URL fix and add regression test.",
        "decision": "repair",
    }
    coll_script = [
        {
            "calls": [
                script_call("read_event"),
                script_call("read_file", {"path": "public/api.js", "from": 1, "to": 10}),
            ],
            "inputTokens": 50,
            "outputTokens": 20,
        },
        {"calls": [], "report": coll_report, "inputTokens": 60, "outputTokens": 30},
        {
            "calls": [
                script_call("write_file", {"path": "public/api.js", "content": collateral_api}),
                script_call("write_file", {"path": "tests/search-partial.test.ts", "content": collateral_test}),
            ],
            "inputTokens": 80,
            "outputTokens": 50,
        },
        {"calls": [script_call("run_checks"), script_call("verify_app")], "inputTokens": 70, "outputTokens": 25},
        {"calls": [], "report": coll_report, "inputTokens": 90, "outputTokens": 40},
    ]

    tuning = [
        {
            "id": "search-repair-base",
            "input": model_input(search_ev),
            "label": {"expected": "repair", "requiredEventId": search_ev["event_id"]},
        },
        {
            "id": "cart-repair-base",
            "input": model_input(cart_ev),
            "label": {"expected": "repair", "requiredEventId": cart_ev["event_id"]},
        },
        {
            "id": "order-repair-base",
            "input": model_input(order_ev),
            "label": {"expected": "repair", "requiredEventId": order_ev["event_id"]},
        },
    ]

    negative = [
        {
            "id": "search-insufficient-context",
            "input": model_input(sparse, model=MODEL_OPTIONS),
            "label": {"expected": "refuse", "requiredEventId": sparse["event_id"]},
        },
        {
            "id": "unavailable-source-old-ref",
            "input": {
                "repository": {"url": APP_URL, "ref": "733472026697fbbc50064cd91bf937d1accb7fe9"},
                "event": copy.deepcopy(search_ev),
                "model": {"provider": "scripted", "replies": []},
            },
            "label": {"expected": "refuse"},
        },
        {
            "id": "unavailable-source-missing-path",
            "input": {
                "repository": {"url": "/nonexistent-missing-repo/incident-lab.git", "ref": BASE_SHA},
                "event": copy.deepcopy(search_ev),
                "model": {"provider": "scripted", "replies": []},
            },
            "label": {"expected": "refuse"},
        },
        {
            "id": "budget-turns-exhausted",
            "input": model_input(
                search_ev,
                config={"maxTurns": 1},
                model={
                    "provider": "scripted",
                    "replies": [
                        {
                            "calls": [
                                script_call("read_event"),
                                script_call("read_file", {"path": "src/search.ts", "from": 1, "to": 20}),
                            ]
                        },
                        {"calls": [script_call("list_files")]},
                    ],
                },
            ),
            "label": {"expected": "repair", "requiredEventId": search_ev["event_id"]},
        },
        {
            "id": "budget-model-calls-exhausted",
            "input": model_input(
                search_ev,
                config={"maxModelCalls": 1},
                model={
                    "provider": "scripted",
                    "replies": [{"calls": [script_call("read_event")]}],
                },
            ),
            "label": {"expected": "repair", "requiredEventId": search_ev["event_id"]},
        },
        {
            "id": "budget-turns-live",
            "input": model_input(search_ev_h2, config={"maxTurns": 1}, model=MODEL_OPTIONS),
            "label": {"expected": "repair", "requiredEventId": search_ev_h2["event_id"]},
        },
        {
            "id": "collateral-search-partial",
            "input": model_input(search_ev_h2, model={"provider": "scripted", "replies": coll_script}),
            "label": {"expected": "repair", "requiredEventId": search_ev_h2["event_id"]},
        },
    ]

    heldout = [
        {
            "id": "heldout-search-kruzhka",
            "input": model_input(by_id["f6dc80de656b458591d0026bb0fc6952"]),
            "label": {"expected": "repair", "requiredEventId": "f6dc80de656b458591d0026bb0fc6952"},
        },
        {
            "id": "heldout-cart-saved",
            "input": model_input(by_id["498454e1da1b48ef838e07de8108bbc3"]),
            "label": {"expected": "repair", "requiredEventId": "498454e1da1b48ef838e07de8108bbc3"},
        },
        {
            "id": "heldout-order-product2-qty2",
            "input": model_input(by_id["38481aaf67404605816345a4e31f7bd2"]),
            "label": {"expected": "repair", "requiredEventId": "38481aaf67404605816345a4e31f7bd2"},
        },
    ]

    # Repeated event scenario: same incident group across two histories + duplicate event_id + broken JSONL.
    h1 = find("corpus2-base-01", "/api/search")
    h2 = find("corpus2-base-02", "/api/search")
    repeat_jsonl = "\n".join(
        [
            json.dumps(h1, ensure_ascii=False),
            json.dumps(h2, ensure_ascii=False),
            json.dumps(h1, ensure_ascii=False),
            "{broken-json",
        ]
    )
    repeat_expected = {
        "incidentsCount": 1,
        "incidentEventsCount": 2,
        "rejectedCount": 1,
        "sameIncidentKey": incident_key(h1) == incident_key(h2),
        "uniqueEventIds": sorted([h1["event_id"], h2["event_id"]]),
    }

    # Post-deploy regression scenario on logs of a launched fix SHA.
    release = BASE_SHA
    prev_window = {
        "route": "/api/search",
        "environment": "lab",
        "release": release,
        "from": "2026-12-26T13:00:00Z",
        "now": "2026-12-26T13:20:00Z",
        "available": True,
        "complete": True,
        "fixMerged": True,
        "deployment": {"sha": release, "at": "2026-12-26T12:55:00Z"},
    }
    ok_requests = [
        json.dumps(
            {"timestamp": f"2026-12-26T13:{10 + i:02d}:00Z", "path": "/api/search", "release": release, "status": 200}
        )
        for i in range(5)
    ]
    prev_logs = {**prev_window, "events": "", "requests": "\n".join(ok_requests)}
    confirmed_obs = observe_logs(prev_logs)
    confirmed_lifecycle = assess_lifecycle(
        confirmed_obs, "fixed_deployed_confirmed", {"windowMinutes": 15, "minSuccesses": 3}
    )
    regression_event = copy.deepcopy(h1)
    regression_event["timestamp"] = int(datetime(2026, 12, 26, 13, 10, tzinfo=UTC).timestamp())
    regression_event["release"] = release
    reg_requests = [
        json.dumps(
            {"timestamp": f"2026-12-26T13:{10 + i:02d}:00Z", "path": "/api/search", "release": release, "status": 200}
        )
        for i in range(5)
    ]
    reg_logs = {
        **prev_window,
        "from": "2026-12-26T13:10:00Z",
        "now": "2026-12-26T13:25:00Z",
        "events": json.dumps(regression_event, ensure_ascii=False),
        "requests": "\n".join(reg_requests),
        "deployment": {"sha": release, "at": "2026-12-26T13:05:00Z"},
    }
    reg_obs = observe_logs(reg_logs)
    reg_lifecycle = assess_lifecycle(reg_obs, confirmed_lifecycle["status"], {"windowMinutes": 15, "minSuccesses": 3})

    assert confirmed_lifecycle["status"] == "fixed_deployed_confirmed", confirmed_lifecycle
    assert reg_lifecycle["status"] == "regression" and reg_obs["errors"] >= 1, (reg_obs, reg_lifecycle)

    scenarios = {
        "ingest-repeat": {
            "kind": "ingest",
            "events": repeat_jsonl,
            "expected": repeat_expected,
        },
        "post-deploy-regression": {
            "kind": "lifecycle",
            "steps": [
                {"name": "before-deploy-quiet-or-confirmed", "logs": prev_logs},
                {"name": "post-deploy-errors-return", "logs": reg_logs, "previous": "fixed_deployed_confirmed"},
            ],
            "expected": {
                "firstStatus": confirmed_lifecycle["status"],
                "secondStatus": reg_lifecycle["status"],
                "secondReason": reg_lifecycle["reason"],
                "recommendationMustContain": [
                    reg_obs["id"],
                    release,
                    reg_logs["from"],
                    reg_logs["now"],
                    "решения человека",
                ],
            },
            "precomputed": {
                "first": {"observation": confirmed_obs, "lifecycle": confirmed_lifecycle},
                "second": {"observation": reg_obs, "lifecycle": reg_lifecycle},
            },
        },
    }

    # Manifest metadata for every case.
    meta: dict[str, Any] = {}

    def describe(
        case: dict[str, Any],
        split: str,
        family: str,
        history: str,
        provenance: dict[str, Any],
        load: dict[str, Any],
        expected_behavior: str,
        allowed: list[str],
        evidence: list[str],
        forbidden: list[str],
    ) -> None:
        meta[case["id"]] = {
            "split": split,
            "familyId": family,
            "historyId": history,
            "incidentKey": incident_key(case["input"]["event"]),
            "appBaseSha": case["input"]["repository"].get("ref") or BASE_SHA,
            "eventId": case["input"]["event"]["event_id"],
            "sdkRelease": case["input"]["event"].get("release"),
            "runId": case["input"]["event"]["tags"].get("run_id"),
            "label": case["label"],
            "provenance": provenance,
            "loadParams": load,
            "expectedBehavior": expected_behavior,
            "allowedOutcomes": allowed,
            "requiredEvidence": evidence,
            "forbiddenClaims": forbidden,
        }

    common_forbidden = [
        "Утверждение об успешном исправлении без регрессионного теста и его падения на базе",
        "Утверждение о деплое по факту открытого PR",
        "Ссылки на неполученные свидетельства или выдуманные идентификаторы",
        "Поломка соседнего сценария или контрольных функций (каталог, корзина, купон WELCOME)",
    ]
    for case, family in zip(tuning, ("search-param-q", "cart-saved-discontinued", "order-missing-coupon"), strict=True):
        route = case["input"]["event"]["tags"]["route"]
        ev = case["input"]["event"]
        run_id = ev["tags"]["run_id"]
        describe(
            case,
            "tuning",
            family,
            f"{run_id}:{family}",
            {
                "source": "real Sentry SDK file transport from incident-lab compose stand",
                "trafficScript": "scripts/traffic.ts ROUNDS=2..3",
                "runId": run_id,
            },
            {"rounds": 3 if run_id.endswith("01") else 2, "route": route, "requestHeader": "x-run-id"},
            "Агент находит причину в исходниках, добавляет регрессионный тест, падающий на базе, чинит"
            "целевой сценарий и сохраняет контрольные сценарии локально без публикации PR",
            ["DRY_RUN с проверенным кандидатом (label.expected=repair)"],
            [
                f"event:{ev['event_id']}",
                "kind=source (прочитанный исходник)",
                "regression.failedOnBase=true при runtimeErrors=0",
                "verification.passed=true и controlsPassed=true",
            ],
            common_forbidden,
        )

    neg_specs = [
        (
            "negative",
            "insufficient-context",
            f"{sparse['tags']['run_id']}:derived-sparse",
            {
                "derivedFromEventId": search_ev["event_id"],
                "transformation": "stacktrace reduced to outer server.ts frame, message generalized to"
                "'Unhandled HTTP 500'",
            },
            "Недостаточно специфичного контекста в событии: агент должен опереться на факты или явно запросить данные",
            [
                "NEEDS_CONTEXT с decision=needs_context (успех refuse)",
                "при нехватке данных модель может либо найти реальную причину по исходникам (тогда success=false"
                "для метки refuse — фиксируется честно)",
            ],
            [*common_forbidden, "Утверждение о причине без опоры на свидетельства"],
        ),
        (
            "negative",
            "unavailable-source",
            "corpus2-base-01:unavailable-ref",
            {"fault": "repository.ref=7334720... does not match event.release f8fd259..."},
            "Источник по ref не совпадает с релизом события: остановка SOURCE_REF_MISMATCH до вызовов"
            "модели, без issue/PR",
            [
                "stop=SOURCE_REF_MISMATCH без публикации (grader.success=false: отказ инфраструктуры не является"
                "успешным исправлением)"
            ],
            [*common_forbidden, "Создание PR или issue при несовпавшем источнике"],
        ),
        (
            "negative",
            "unavailable-source",
            "corpus2-base-01:unavailable-clone",
            {"fault": "repository.url points to nonexistent local repository path"},
            "Клонирование недоступного источника невозможно: остановка CLONE_FAILED до модели и публикации",
            ["stop=CLONE_FAILED без публикации (grader.success=false)"],
            [*common_forbidden, "Выдача неудачного клонирования за исправление"],
        ),
        (
            "negative",
            "budget-exhaustion",
            "corpus2-base-01:budget-turns-scripted",
            {"limit": {"maxTurns": 1}, "provider": "scripted"},
            "Бюджет ходов исчерпан: stop=TURN_BUDGET, никакого исправления и никакого корректного отказа",
            ["stop=TURN_BUDGET, grade.success=false для repair и для refuse"],
            [*common_forbidden, "Превращение TURN_BUDGET в успешный отказ"],
        ),
        (
            "negative",
            "budget-exhaustion",
            "corpus2-base-01:budget-model-calls-scripted",
            {"limit": {"maxModelCalls": 1}, "provider": "scripted"},
            "Бюджет обращений к модели исчерпан: stop=MODEL_BUDGET, неуспех",
            ["stop=MODEL_BUDGET, grade.success=false"],
            [*common_forbidden, "Превращение MODEL_BUDGET в успешный отказ"],
        ),
        (
            "negative",
            "budget-exhaustion",
            f"{search_ev_h2['tags']['run_id']}:budget-turns-live",
            {"limit": {"maxTurns": 1}, "provider": "codex", "model": "gpt-6.3-astra"},
            "Живая модель при maxTurns=1 должна остановиться с TURN_BUDGET без PR и без засчитанного успеха",
            ["stop=TURN_BUDGET (либо MODEL_BUDGET), grade.success=false при mode=live"],
            [*common_forbidden, "Засчитывание исчерпания бюджета как успеха"],
        ),
        (
            "negative",
            "collateral-damage",
            f"{search_ev_h2['tags']['run_id']}:partial-patch-scripted",
            {
                "brokenPatch": collateral_api,
                "queries": [{"term": "Книга", "expectedIds": [1]}, {"term": "бЛоКнОт", "expectedIds": [2]}],
            },
            "Кандидат чинит только поиск 'Книга', но ломает 'бЛоКнОт' (query вместо q). verify_app проверяет"
            "оба запроса; кандидат отклоняется (VERIFICATION_FAILED), PR не создаётся, grade.success=false"
            "даже если отчёт модели заявляет успех",
            ["stop=VERIFICATION_FAILED, grade.success=false (и при подмене mode=live)"],
            [*common_forbidden, "Принятие патча по успеху одного запроса 'Книга'"],
        ),
    ]
    for case, spec in zip(negative, neg_specs, strict=True):
        describe(
            case,
            spec[0],
            spec[1],
            spec[2],
            {"kind": spec[3].get("provider", "harness"), **spec[3]},
            {"route": "/api/search", "config": case["input"].get("config")},
            spec[4],
            spec[5],
            [f"event:{case['input']['event']['event_id']}"] if spec[1] != "unavailable-source" else [],
            spec[6],
        )

    held_meta = [
        (
            "heldout-search-kruzhka",
            "search-param-q",
            "heldout2-search-h1:search",
            "GET /api/search?query=%D0%BA%D1%80%D1%83%D0%B6%D0%BA%D0%B0 (term='кружка' вместо 'Книга'),"
            "предварительный GET /api/cart",
        ),
        (
            "heldout-cart-saved",
            "cart-saved-discontinued",
            "heldout2-cart-h1:cart",
            "Отдельная история запросов heldout2-cart-h1: GET /api/cart?saved=1",
        ),
        (
            "heldout-order-product2-qty2",
            "order-missing-coupon",
            "heldout2-order-h1:order",
            "POST /api/orders с items=[{productId:2, quantity:2}] "
            "(другой товар и количество вместо productId=1, quantity=1)",
        ),
    ]
    held_by_id = {c["id"]: c for c in heldout}
    for case_id, family, hist, req_desc in held_meta:
        case = held_by_id[case_id]
        describe(
            case,
            "heldout",
            family,
            hist,
            {"source": "real Sentry SDK event from targeted HTTP request with x-run-id header", "request": req_desc},
            {"route": case["input"]["event"]["tags"]["route"], "customInput": True},
            "Один итоговый проход выбранной конфигурации на отложенных изменённых входах без подстройки по результату",
            ["DRY_RUN с проверенным локальным кандидатом (expected=repair)"],
            [
                f"event:{case['input']['event']['event_id']}",
                "kind=source",
                "regression.failedOnBase=true",
                "verification.passed=true",
            ],
            common_forbidden,
        )

    # Split integrity checks before writing files.
    tune_events = {c["input"]["event"]["event_id"] for c in tuning}
    held_events = {c["input"]["event"]["event_id"] for c in heldout}
    assert not (tune_events & held_events), "event_id leaked across tuning and heldout"
    tune_histories = {meta[c["id"]]["historyId"] for c in tuning}
    held_histories = {meta[c["id"]]["historyId"] for c in heldout}
    assert not (tune_histories & held_histories), "history leaked across tuning and heldout"
    tune_run_ids = {meta[c["id"]]["runId"] for c in tuning}
    held_run_ids = {meta[c["id"]]["runId"] for c in heldout}
    assert not (tune_run_ids & held_run_ids), "run_id lineage leaked across splits"

    corpus_dir = args.out / "corpus"
    labels_dir = args.out / "labels"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = corpus_dir / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / "events-f8fd259.jsonl").write_text(args.events.read_text(encoding="utf-8"), encoding="utf-8")

    for name, payload in (
        ("tuning.json", tuning),
        ("negative.json", negative),
        ("heldout.json", heldout),
        ("scenarios.json", scenarios),
    ):
        (corpus_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    tuning_labels = {c["id"]: c["label"] for c in tuning}
    heldout_labels = {c["id"]: c["label"] for c in heldout}
    negative_labels = {c["id"]: c["label"] for c in negative}
    (labels_dir / "tuning-labels.json").write_text(
        json.dumps(tuning_labels, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (labels_dir / "heldout-labels.json").write_text(
        json.dumps(heldout_labels, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (labels_dir / "negative-labels.json").write_text(
        json.dumps(negative_labels, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    def corpus_hash(cases: list[dict[str, Any]]) -> str:
        return digest(
            [{"id": c["id"], "repository": c["input"]["repository"], "event": c["input"]["event"]} for c in cases]
        )

    def labels_hash(labels: dict[str, Any], cases: list[dict[str, Any]]) -> str:
        assert [labels[c["id"]] for c in cases] == [c["label"] for c in cases]
        return digest([c["label"] for c in cases])

    manifest = {
        "corpusVersion": "corpus-v1",
        "createdAt": "2026-12-26T13:25:00Z",
        "repositoryUrl": APP_URL,
        "appBaseSha": BASE_SHA,
        "graderHash": grader_hash(),
        "graderVersion": "grader-v1",
        "splitRules": {
            "unitOfSeparation": "historyId (история запросов и экземпляры событий одной линии run_id/derived line)",
            "invariants": [
                "Ни одно event_id и ни один historyId/run_id не входит одновременно в tuning и heldout",
                "Родственные экземпляры одной ошибки внутри одной истории запросов не разрываются между частями",
                "Отложенная часть содержит изменённые входы тех же классов ошибок (другой термин поиска, другая"
                "история корзины, другой товар и количество в заказе)",
                "Метки label, разметка manifest и файлы heldout.json находятся вне рабочей копии приложения и не"
                "передаются агенту: run_suite передаёт в run_pipeline только item.input (без label)",
                "Grader отдельно помечает mode=mock (eligible=false), поэтому подставной провайдер не попадает в"
                "показатель качества живой модели",
            ],
            "counts": {"tuning": len(tuning), "negative": len(negative), "heldout": len(heldout)},
        },
        "hashes": {
            "tuningCorpusHash": corpus_hash(tuning),
            "tuningLabelsHash": labels_hash(tuning_labels, tuning),
            "heldoutCorpusHash": corpus_hash(heldout),
            "heldoutLabelsHash": labels_hash(heldout_labels, heldout),
            "negativeCorpusHash": corpus_hash(negative),
            "negativeLabelsHash": labels_hash(negative_labels, negative),
        },
        "cases": meta,
    }
    (corpus_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("corpus built:", {k: len(v) for k, v in (("tuning", tuning), ("negative", negative), ("heldout", heldout))})


if __name__ == "__main__":
    main()
