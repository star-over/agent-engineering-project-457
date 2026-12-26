# Оценка и улучшение агента

[![hexlet-check](https://github.com/star-over/agent-engineering-project-457/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/star-over/agent-engineering-project-457/actions)
[![checks](https://github.com/star-over/agent-engineering-project-457/actions/workflows/ci.yml/badge.svg)](https://github.com/star-over/agent-engineering-project-457/actions)

Экспериментальный репозиторий проекта «Оценка и улучшение агента»: перенесённый агент разбора инцидентов, корпус событий Sentry SDK, независимые грейдеры, модельный судья и его калибровка, изолированный раннер повторов и парное сравнение конфигураций.

## Источник агента и базовая версия

- Репозиторий первого проекта: https://github.com/star-over/agent-engineering-project-453
- Перенесённый коммит: `b2b69773635c1be0316cd15785eeeb72dc15065f` (дерево `864c1e558a314948ee33b77de62db457915a1865`). Перенесены отслеживаемые файлы агента через экспорт содержимого; `.git/`, окружения, кэши, `var/` и ключи не переносились. Исторический контракт первого проекта сохранён в `docs/agent-contract-v1.md`, контракт второго проекта остаётся в `docs/contracts.md` без изменений.
- Приложение для опытов: https://github.com/star-over/incident-lab (шаблон [hexlet-components/incident-lab](https://github.com/hexlet-components/incident-lab)).
- SHA базового коммита переноса (до экспериментов и изменений поведения агента): `329502db4d1c8ed37fb22d8a73390bf7dfc71117`.
- Базовый SHA приложения с воспроизводимыми ошибками и зелёным CI: `f8fd259134bd2a25b5b281cfe7bfd826828c49fd` (шаблонное дерево исходного кода приложения совпадает с `7334720`/`4991153`; два коммита в `main` репозитория приложения обновили только команду `betterleaks` в CI и lock-файл транзитивных зависимостей от свежих CVE `osv-scanner`).

### Проверка базовой версии на живой модели `gpt-6.3-astra`

- Локальный проход `dryRun=true` (без GitHub issue/PR): итог `DRY_RUN`, проверенное локальное дерево `4ef653b4c11337183b54bd7c50974f3cd3fa42ec`, `verification.release == localCommitSha`, `regression.failedOnBase=true`, контрольные проверки пройдены. Запись сохранена в `evals/results/baseline-dry-run.json`, грейдер выдаёт `success=true` для `expected=repair`.
- Отдельный живой проход публикации: `stop=PR_OPENED`, `ciStatus=success`.
  - Issue: https://github.com/star-over/incident-lab/issues/4
  - PR: https://github.com/star-over/incident-lab/pull/5
  - CI: https://github.com/star-over/incident-lab/actions/runs/51953683189/job/160630990824
  - Проверенный локальный коммит `localCommitSha` (`verification.release`): `171c03335793f093cc6e53439155339316200a43`
  - Опубликованный коммит `commitSha` (`publication.commitSha`): `4856811e19ac09814b65101a6112434a90acb0d3` (отличается от локального из-за создания коммита через Git Database API)
  - Дерево `treeSha` (совпадает локальное, в `publication.treeSha` и записано в PR): `01df2ff32dd08bb868194f6a624bf7eb8eae6499`
  - Полный результат: `evals/results/baseline-live-run.json`.

### Итоги эвалов и выбранной конфигурации

- Независимый грейдер проверен на 25 кейсах (2 настоящих позитивных прохода живой модели приняты, 23 испорченных варианта отклонены — `reports/grader-acceptance.md`). Проверки корпуса (повтор события, регрессия после деплоя, недоступный источник, бюджеты, частичный патч с побочной поломкой) прошли с `allPassed=true` (`reports/corpus.md`).
- Модельный судья на живой модели сопоставлен с слепой ручной разметкой 10 образцов (`reports/judge-calibration.md`): `agreement=1.0`, `abstentions=1` (`abstentionRate=0.1`), `falseSupport=0`, `falseRejection=0`; судья оставлен строго в роли `advisory` (в смещённой выборке 9/10 `supported`, поэтому `falseSupport` имеет широкую верхнюю границу).
- Два предварительно зарегистрированных эксперимента (`reports/experiments.md`, гипотезы до старта серий в `evals/experiments/HYPOTHESES.md`), по 3 случаям × 3 живых повтора на сторону (`dryRun=true`, без размножения issue/PR):
  - Эксперимент 1 (описание `read_file`): 9/9 против 9/9, `delta=0.0`, но кандидат израсходовал на 23% больше токенов (1.37M против 1.12M).
  - Эксперимент 2 (дополнение `config.system`): 9/9 против 9/9, `delta=0.0`, снижение токенов −4,3% в пределах шума между повторными сериями базы (~8,8%).
  - По предзарегистрированному правилу сохранена базовая конфигурация (`329502db...`); её однократная проверка на отложенной части с изменёнными входами дала **9/9** успешных проверенных локальных исправлений (`evals/results/heldout-suite.json`).
- Итоговый живой проход выбранной базовой конфигурации на корзине подтверждён issue https://github.com/star-over/incident-lab/issues/7, PR https://github.com/star-over/incident-lab/pull/8 и зелёным CI (`ciStatus=success`, run `51960397989`, `treeSha` локального проверенного дерева и `publication.treeSha` совпадают). Вместе с поиском (issue #4, PR #5, CI зелёный) это два разных маршрута с настоящими PR и зелёным CI. Разбор реального `CI_FAILED` первой попытки на корзине (`readonly database` из-за unit-импорта `store.ts` без изолированного `DATA_DIR` под UID 1000) дан в `reports/final.md`.
- Полная итоговая сводка версий, команд повторения и ограничений: `reports/final.md`.

## Стек и модель

- Python 3.14, официальный `openai-agents==0.26.0` (`Runner`), `httpx`; тесты `pytest`, линтеры `ruff` и `mypy --strict`.
- Среда приложения incident-lab: Node 26, `pnpm@12.11.2`; зависимости ставятся из офлайн-хранилища `/opt/incident-pnpm-store` (переменная `APP_PNPM_STORE`).
- Провайдеры модели: `scripted` (механика и тесты, `mode=mock`), `codex` (живая сессия Codex CLI через Responses API, `mode=live`), `openai` (`MODEL_API_KEY`) и `compatible` (`MODEL_API_KEY` + `MODEL_BASE_URL`). Подробнее в `docs/model-setup.md`.

## Команды

```bash
make setup   # uv sync --frozen
make start   # HTTP-сервер POST /check и GET /health на HOST/PORT (0.0.0.0:8080)
make test    # pytest
make lint    # ruff check, ruff format --check, mypy

# CLI
uv run --frozen python -m incident_agent.cli --command ingest --events /path/events.jsonl
uv run --frozen python -m incident_agent.cli --command run --input input.json --output var/run.json
```

Секреты (`MODEL_API_KEY`, `GH_TOKEN`) и файл сессии Codex читаются только обвязкой процесса, не передаются модели, инструментам и дочерним командам приложения и не записываются в Git. Храните их в `.env` вне Git или в переменных окружения.

## Запуск в Docker (воспроизводимое окружение)

Образ содержит Python 3.14 в `/opt/venv`, Node 26, `pnpm@12.11.2`, `make` и заполненное офлайн-хранилище зависимостей приложения `/opt/incident-pnpm-store` (переменная `APP_PNPM_STORE`). Dockerfile содержит `HEALTHCHECK` для `/health`. После сборки сеть не нужна ни для `make test`/`make lint` агента, ни для `make test`/`make lint` и `node src/server.ts` приложения в рабочих копиях.

```bash
docker build -t incident-evals-agent .
docker run --rm -p 8080:8080 incident-evals-agent
# в другом терминале:
curl http://127.0.0.1:8080/health
curl -X POST http://127.0.0.1:8080/check -H 'content-type: application/json' \
  -d '{"operation":"calibrate","rows":[{"human":"unsupported","predicted":"supported"},{"human":"supported","predicted":"supported"},{"human":"supported","predicted":"uncertain"}]}'
```

## Операции `POST /check` и CLI

HTTP-сервер принимает JSON до 4 МБ на `POST /check`. Для всех операций, кроме `run`, поля лежат рядом с `operation`; для `run` вход находится в `input`. Ответ — сам результат без обёртки; отказ — `{"error": "CODE_ИЛИ_ПРИЧИНА"}`.

| `operation` | Вход | Что возвращает |
| --- | --- | --- |
| `ingest` | `events` (строка JSONL), `filters` | Группы `incidents` (ключ зависит от маршрута, типа исключения и последнего `in_app` файла/функции) и `rejected`; дедупликация по `event_id` |
| `tools`, `investigate` | `repository` (`url`+`ref` или `files`), `event`, `calls` / `model`, `config` | Результаты инструментов и свидетельства или цикл расследования (`stop`, `report`, `validationErrors`, `evidence`, `trace`, `turns`, токены, `toolsHash`) |
| `run` | `input` (`repository`, `event`, `model`, опционально `github`, `config`, `dryRun`, `statePath`) | Полный проход обвязки: `baselineChecks`, `baseline`, `investigation`, `repair`, `regression`, `checks`, `localCommitSha`, `verification`, `treeSha`, `commitSha`, `publication`, `stop` |
| `grade` | `run`, `label` (`expected`: `repair`/`pr`/`refuse`, опционально `requiredPaths`, `requiredEventId`) | 10 независимых признаков: `allowedChanges`, `eligible`, `completed`, `references`, `event`, `paths`, `behavior`, `publication`, `regressionTest`, `success` |
| `suite` | `cases` (`[{id, input, label}]`), `repeats`, `maxAttempts`, опционально `maxDurationMs`, `maxModelTurns` | `version`, `model`, хеши (`configHash`, `corpusHash`, `labelsHash`, `graderHash`), `rows`, `stop` и `checkpoint` (прочитанный с диска после последней попытки) |
| `compare` | `left`, `right` (результаты `suite`) | `count`, `cases`, `wins`, `regressions`, `delta`, `interval95` (кластерный bootstrap по случаям), `seed`, статистика времени/токенов/незавершённых и `pairs` |
| `judge` | `run`, `model` настройки настоящей модели | Вердикт `{verdict, reason, model, rubricHash, role: "advisory"}`. Для `provider=scripted` — `{"error": "MOCK_IS_NOT_JUDGE"}` |
| `calibrate` | `rows` (`[{human, predicted}]` со значениями `supported`/`unsupported`/`uncertain`) | `count`, `abstentions`, `agreement`, `falseSupport`, `falseRejection` (неопределённые ответы остаются в знаменателе `agreement`) |
| `observe`, `observe_logs` | `observation` / `logs`, `previous` или `confirmedBefore`, `config` | Состояние жизненного цикла исправления; `observe_logs` дополнительно возвращает вычисленное `observation` |

CLI вызывает тот же код, что и HTTP (`incident_agent.acceptance.execute`):

```bash
uv run --frozen python -m incident_agent.cli --command grade --input grade-input.json --output var/grade.json
uv run --frozen python -m incident_agent.cli --command compare --input compare-input.json --output var/compare.json
uv run --frozen python -m incident_agent.cli --command suite --input suite-input.json --output var/suite.json
make eval ARGS="--input suite-input.json --output var/suite.json"
```

### Правила независимого грейдера и раннера

- Грейдер не вызывает `pipeline`/`policy` и ничего не публикует. Он проверяет только записи обвязки и то, что ссылки отчёта существуют среди реально полученных свидетельств (а факт ссылается на событие).
- `mode != "live"` даёт `eligible=false` и `success=false` — подставная модель никогда не попадает в показатель качества живой модели.
- Метка `refuse` засчитывается только при `stop=NEEDS_CONTEXT`, `decision=needs_context` и валидных свидетельствах. `TURN_BUDGET`/`MODEL_BUDGET`/`TOOL_BUDGET`, `CLONE_FAILED`, `SOURCE_REF_MISMATCH`, падение тестов или поломка контрольного/соседнего сценария остаются неуспехом.
- `suite` всегда запускает попытки с `dryRun=true` и удаляет `github` из входа попытки: повторные эвалы не создают issue/PR. Каждая попытка получает новый рабочий клон (отдельный `git clone`/`init` в `var/workspaces/run-*`), новый `DATA_DIR` при проверке поведения и новый каталог `statePath`; после каждой попытки атомарно перезаписывается `suite.json`. Ограничения `maxAttempts`, `maxModelTurns` (общий бюджет обращений к модели по ходам серии) и `maxDurationMs` останавливают запуск новых попыток с явным `stop` и сохранённым частичным `checkpoint`.

## Воспроизведение приложения и живых серий

1. Создайте репозиторий из шаблона [incident-lab](https://github.com/hexlet-components/incident-lab) через **Use this template → Create a new repository** (или используйте `https://github.com/star-over/incident-lab`). Включите Issues и Actions. Исходный `main` шаблона имеет два внешних дефекта CI (`betterleaks 2` CLI и свежие CVE в lock-файле на шаге `osv-scanner`) — у нас они исправлены в `main` на коммите `f8fd259134bd2a25b5b281cfe7bfd826828c49fd` (см. `reports/baseline.md`).
2. Поднимите приложение с меткой релиза равной SHA кода:

```bash
RELEASE=$(git rev-parse HEAD)
LOCAL_UID=0 LOCAL_GID=0 RELEASE="$RELEASE" APP_PORT=8088 docker compose up --build -d --wait
docker compose exec -T -e TRAFFIC_RUN_ID=run-01 -e ROUNDS=3 app node scripts/traffic.ts
docker compose exec -T app node scripts/events.ts
# события Sentry SDK: ./var/events.jsonl
```

3. Запуск серии живых эвалов на точном снимке кода агента (например, базовом `329502db...` или кандидате `8fa20e59...`). Подготовьте каталог снимка командой `git archive <sha> incident_agent | tar -x -C /tmp/snap-base` и выполните внутри собранного образа (здесь используется живой провайдер `codex`; для OpenAI замените `--model-json` на `{"provider":"openai","id":"..."}` и передайте `MODEL_API_KEY`):

```bash
docker run --rm --no-healthcheck \
  -e CODEX_AUTH_FILE=/run/codex/auth.json -e CODEX_TOKEN_CACHE=/tmp/codex-token-cache.json \
  -v "$HOME/.codex/auth.json:/run/codex/auth.json:ro" \
  -v /tmp/snap-base:/snap:ro \
  -v "$PWD/evals/corpus:/corpus:ro" \
  -v "$PWD/var/exp-out:/exp_out" \
  incident-evals-agent \
  sh -c "mkdir -p /tmp/work && cd /tmp/work && /opt/venv/bin/python /app/scripts/run_live_suite.py \
    --cases /corpus/tuning.json --snapshot-dir /snap --agent-version <SHA_СНИМКА> \
    --out /exp_out/run-a --repeats 3 --concurrency 3"
```

На хосте без Docker (Linux с Node 26, pnpm 12 и заранее заполненным `APP_PNPM_STORE`) серии запускаются так:

```bash
PYTHONPATH=/tmp/snap-base uv run --frozen python scripts/run_live_suite.py \
  --cases evals/corpus/tuning.json --snapshot-dir /tmp/snap-base --agent-version 329502db... \
  --out var/exp/base --repeats 3 --concurrency 3
```

Скрипт подменяет только пакет кода агента из снимка, а грейдер и раннер (`evals.py`) оставляет одной и той же версии для обеих сторон (`graderHash` совпадает). Для эксперимента 2 дополнительно передаётся `--config-json` с полным текстом `system` из `evals/experiments/exp2-candidate-config.json` (этот файл использовался в наших сериях через аргумент `{"system": "..."}`).

## Корпус, артефакты и отчёты

- Корпус и разметка: `evals/README.md`, `evals/corpus/manifest.json`, `evals/corpus/tuning.json`, `negative.json`, `heldout.json`, `scenarios.json`, разметка отдельно в `evals/labels/`.
- Предварительная регистрация гипотез: `evals/experiments/HYPOTHESES.md` (коммит `22713f925fdfc3261b1ed3fb21d3123e11328141` до старта серий).
- Отчёты и результаты:
  - `reports/baseline.md` и `evals/results/baseline-*.json` — базовая версия и живые проходы до экспериментов.
  - `reports/grader-acceptance.md` и `evals/results/grader-acceptance.json` — таблица принятия правильных и испорченных результатов грейдером.
  - `evals/results/corpus-checks.md` / `.json` и `evals/results/runs/` — проверка повторов события, регрессии после запуска исправления, недоступного источника, бюджета и кандидата с побочной поломкой.
  - `reports/judge-calibration.md` и `evals/judge/` — рубрика, слепая ручная разметка, оценки судьи и решение о его применимости.
  - `reports/experiments.md` и `evals/results/comparisons.json` — два парных эксперимента, интервалы неопределённости, затраты, решение и однократная проверка на отложенной части.
  - `reports/final.md` — итоговая сводка всей работы, версий, живых ссылок и нерешённых случаев.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
