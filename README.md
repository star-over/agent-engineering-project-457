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

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
