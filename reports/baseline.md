# Базовая версия агента (перенос и фиксация до экспериментов)

## Источник и перенос

- Источник: https://github.com/star-over/agent-engineering-project-453
- SHA коммита источника: `b2b69773635c1be0316cd15785eeeb72dc15065f` (SHA дерева `864c1e558a314948ee33b77de62db457915a1865`).
- Способ переноса: скопированы отслеживаемые файлы пакета `incident_agent/`, тестов `tests/`, `pyproject.toml`, `uv.lock`, `.python-version`, `Makefile`, `Dockerfile`, `.dockerignore`, `.gitignore` и каталоги `.dependency-seed`, `.dependency-seed-live`. `.git/`, `.venv/`, кэши, `var/` и ключи не переносились. Исторический контракт первого проекта сохранён как `docs/agent-contract-v1.md` и `docs/model-setup.md`; `docs/contracts.md` и `examples/` второго проекта оставлены в исходном виде стартера.
- SHA базового коммита переноса: `329502db4d1c8ed37fb22d8a73390bf7dfc71117` (ветка `main` репозитория `https://github.com/star-over/agent-engineering-project-457`).
- Восстановление базовой реализации: `git fetch origin && git archive 329502db4d1c8ed37fb22d8a73390bf7dfc71117 incident_agent` (либо `git checkout 329502db...` в отдельном worktree). Этот коммит используется как базовый снимок кода для всех серий экспериментов.
- Проверки базового коммита в Linux-контейнере (образ `evals-agent:base`): `make test` — 17 passed, `make lint` — `ruff check`, `ruff format --check` и `mypy` (strict) без ошибок.

## Приложение и базовый SHA

- Репозиторий приложения: https://github.com/star-over/incident-lab (создан из шаблона [hexlet-components/incident-lab](https://github.com/hexlet-components/incident-lab)).
- Базовый SHA приложения для корпуса и экспериментов: `f8fd259134bd2a25b5b281cfe7bfd826828c49fd`. На нём воспроизводятся все три исходные ошибки (`/api/search`, `/api/cart`, `/api/orders`).
- О внешних поломках CI шаблона (найдены и устранены в обслуживании `main` репозитория приложения, вне работы агента):
  1. Изначальный `main` использовал `betterleaks dir --no-banner .` при `betterleaks = "latest"` в `mise.toml`: свежий betterleaks 2 сменил синтаксис (`betterleaks fs`), шаг `Secrets` падал с exit code 80 даже на чистом `main` (run `51360748591`). В upstream вышел коммит `7ac11f9` (`betterleaks = "2"`, `betterleaks fs`); мы синхронизировали коммитом `4991153de987d39a091e79a7031c37eb010951b4`.
  2. После этого шаг `Dependency vulnerabilities` (`osv-scanner scan --lockfile pnpm-lock.yaml`) падал на транзитивных зависимостях исходного lock-файла (`glob 14.0.3`, `minimatch 11.0.4`, `postcss-selector-parser 7.1.7`, `vite 8.3.5` — 7 известных уязвимостей; upstream `main` тоже падал на этом шаге в run `51810593709`). Коммит `f8fd259` выполнил `pnpm update --lockfile-only glob minimatch postcss-selector-parser vite` (обновление в пределах объявленных диапазонов без правки `package.json` и кода приложения). CI push `main` на `f8fd259` (run `51952701992`) прошёл успешно (`success`). Агент во время расследования по-прежнему не может менять `CI`, `package.json`, `pnpm-lock.yaml` или `mise.toml`.
  3. Зависимости для нового lock-файла заполнены в офлайн-хранилище образа агента через `.dependency-seed-live` (наряду с `.dependency-seed` для lock-файла фикстур автопроверки). Интерпретатор Python в образе — `/opt/venv/bin/python` (Python 3.14 через `uv`).

## События и нагрузка

- Стенд запускался через `docker compose up --build -d --wait` с `LOCAL_UID=0 LOCAL_GID=0 RELEASE=<baseSha> APP_PORT=8088` (на Windows `make up` без переопределения UID подставляет `$(id -u)` из Git Bash, и SQLite падает с `readonly database`).
- Нагрузка: `scripts/traffic.ts` с `TRAFFIC_RUN_ID=corpus2-base-01` (`ROUNDS=3`) и `corpus2-base-02` (`ROUNDS=2`). События Sentry SDK сохраняются файловым транспортом в `var/events.jsonl` без аккаунта и сети Sentry; фильтруются по `release == baseSha`. Выгрузка из 18 событий на этом релизе сохранена в `evals/corpus/raw/events-f8fd259.jsonl`.

## Проход 1: локальный `dryRun=true` (живая модель, без публикации)

- Модель: `gpt-6.3-astra` через сессию Codex CLI (адаптер `CodexResponsesModel` к официальному SDK `openai-agents==0.26.0` `Runner`, `mode=live`). Токен сессии читает только модельный адаптер, в окружение приложения не попадает.
- Вход: событие `/api/search` `61260130d1e540eaac4535ff46d56d1f` из истории `corpus2-base-01`, `dryRun=true`, `repository.url=https://github.com/star-over/incident-lab`, `ref=f8fd259134bd2a25b5b281cfe7bfd826828c49fd`.
- Исход: `stop=DRY_RUN`, `mode=live`, длительность 189715 мс, `publication` отсутствует (в GitHub ничего не создавалось).
- Базовое поведение: `baseline.passed=false`, `baseline.targetPassed=false`, `controlsPassed=true` (исходный дефект воспроизведён).
- Регрессионный тест: `failedOnBase=true`, `failedTests=1`, `runtimeErrors=0`.
- Проверка кандидата: `checks.passed=true`, `verification.passed=true`, `targetPassed=true`, `controlsPassed=true`.
- SHA: `baseSha=f8fd259134bd2a25b5b281cfe7bfd826828c49fd`, `localCommitSha=ec3ded8d47d70489ed6714aa9d881e1234aa09e0` (`verification.release` совпадает), `treeSha=4ef653b4c11337183b54bd7c50974f3cd3fa42ec`. Изменённые файлы: public/api.js, tests/search.test.ts.
- Использование модели: {"investigation": {"stop": "COMPLETE", "turns": 3, "calls": 8, "inputTokens": 17683, "outputTokens": 1202, "costUsd": null}, "repair": {"stop": "COMPLETE", "turns": 11, "calls": 16, "inputTokens": 101090, "outputTokens": 5438, "costUsd": null}}. `costUsd` = null (OAuth-провайдер стоимость не возвращает, ноль не подставлялся).
- Независимый грейдер (`label.expected=repair`, `requiredEventId=61260130d1e540eaac4535ff46d56d1f`): `success=true`, `eligible=true`.

## Проход 2: живой проход с публикацией (`dryRun` не задан)

- Исход: `stop=PR_OPENED`, `mode=live`, длительность 250136 мс, `ciStatus=success`.
- Issue: https://github.com/star-over/incident-lab/issues/4 (создано в первом проходе на том же ключе инцидента и найдено повторно по маркеру без дублирования).
- PR: https://github.com/star-over/incident-lab/pull/5 (обновлён новым коммитом от нового базового SHA с сохранением fast-forward и нового дерева).
- CI: https://github.com/star-over/incident-lab/actions/runs/51953683189/job/160630990824 — check-run `check` завершился `success` для опубликованного `commitSha` (проверка `status=completed` и `conclusion=success`).
- Сверка SHA и дерева:
  - `baseSha` = `f8fd259134bd2a25b5b281cfe7bfd826828c49fd`
  - локальный проверенный `localCommitSha` = `171c03335793f093cc6e53439155339316200a43` (равен `verification.release`)
  - опубликованный `commitSha` = `4856811e19ac09814b65101a6112434a90acb0d3` (равен `publication.commitSha`; отличается от локального, так как GitHub Git Database API создаёт коммит с другими метаданными)
  - `treeSha` = `01df2ff32dd08bb868194f6a624bf7eb8eae6499` — совпадает с локальным деревом, `publication.treeSha` и деревом опубликованного коммита (проверка `PUBLISHED_TREE_MISMATCH` в `github.py` проходит). В теле PR дословно присутствуют `Closes #4`, полный `treeSha`/`baseSha` и разделы `## Риски`, `## Границы проверки`, `## Как отменить изменение`.
- Независимый грейдер (`expected=pr`): `success=true`, `publication=true`, `behavior=true`.
- Полные записи обоих прогонов: `evals/results/baseline-dry-run.json` и `evals/results/baseline-live-run.json`.
