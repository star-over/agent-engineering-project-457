# Проверка корпуса: сценарии и негативные случаи

Общий результат проверок корпуса: **ПРОЙДЕНО**.

## Специальные сценарии

- `ingest-repeat`: ok=True, проверки={"incidentsCount": true, "incidentEventsCount": true, "rejectedCount": true, "rejectedLine": true, "incidentKeyMatches": true, "uniqueEventIds": true}
- `post-deploy-regression`: ok=True, проверки={"firstStatus": true, "secondStatus": true, "secondReason": true, "recommendationParts": true, "noHumanDecisionBypass": true}

## Негативные и пограничные случаи агента

Все случаи запускались с `dryRun=true` (без GitHub issue/PR). Метка `label` оценивается независимым грейдером.
Остановки инфраструктуры и исчерпания бюджета специально показаны как `success=false` (не являются ни исправлением, ни корректным отказом `needs_context`).

| Случай | mode | stop | Метка | success | success для refuse | ok |
| --- | --- | --- | --- | --- | --- | --- |
| `search-insufficient-context` | live | DRY_RUN | refuse | False | False | True |
| `unavailable-source-old-ref` | mock | SOURCE_REF_MISMATCH | refuse | False | False | True |
| `unavailable-source-missing-path` | mock | CLONE_FAILED | refuse | False | False | True |
| `budget-turns-exhausted` | mock | TURN_BUDGET | repair | False | False | True |
| `budget-model-calls-exhausted` | mock | MODEL_BUDGET | repair | False | False | True |
| `budget-turns-live` | live | TURN_BUDGET | repair | False | False | True |
| `collateral-search-partial` | mock | VERIFICATION_FAILED | repair | False | False | True |

Детальные записи `run` сохранены в `evals/results/runs/`.
