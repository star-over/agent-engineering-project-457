# Оценка и улучшение агента

[![hexlet-check](https://github.com/star-over/agent-engineering-project-457/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/star-over/agent-engineering-project-457/actions)
[![checks](https://github.com/star-over/agent-engineering-project-457/actions/workflows/ci.yml/badge.svg)](https://github.com/star-over/agent-engineering-project-457/actions)

Экспериментальный репозиторий проекта «Оценка и улучшение агента»: перенесённый агент разбора инцидентов, корпус событий Sentry SDK, независимые грейдеры, модельный судья и его калибровка, изолированный раннер повторов и парное сравнение конфигураций.

## Источник агента и базовая версия

- Репозиторий первого проекта: https://github.com/star-over/agent-engineering-project-453
- Перенесённый коммит: `b2b69773635c1be0316cd15785eeeb72dc15065f` (дерево `864c1e558a314948ee33b77de62db457915a1865`). Перенесены отслеживаемые файлы агента через экспорт содержимого; `.git/`, окружения, кэши, `var/` и ключи не переносились. Исторический контракт первого проекта сохранён в `docs/agent-contract-v1.md`, контракт второго проекта остаётся в `docs/contracts.md` без изменений.
- Приложение для опытов: https://github.com/star-over/incident-lab (шаблон [hexlet-components/incident-lab](https://github.com/hexlet-components/incident-lab)).
- Базовый SHA приложения с воспроизводимыми ошибками и актуальным CI (`betterleaks 2`): `4991153de987d39a091e79a7031c37eb010951b4`.
- SHA базового коммита переноса (до экспериментов с конфигурацией агента): фиксируется в разделе «Версии» после коммита переноса.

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
