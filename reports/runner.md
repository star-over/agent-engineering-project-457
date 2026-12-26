# Раннер повторов `suite` (шаг 5)

## Контракт и механика

Операция `suite` (`incident_agent.evals.run_suite`, HTTP `POST /check` и CLI `--command suite`) реализует:

- Вход `cases` (`{id, input, label}`), `repeats` (номера `repeat` от `0` до `repeats-1`, валидация `1 <= repeats <= 20`), `maxAttempts`, а также опциональные бюджеты времени `maxDurationMs` (псевдоним `timeBudgetMs` в HTTP) и обращений к модели `maxModelTurns` (общий лимит суммы ходов модели этапов).
- Каждая попытка вызывает **тот же** `run_pipeline` рабочего агента (функция в `runner` либо дефолтный `pipeline.run_pipeline`), принудительно с `dryRun=True` и с удалённым полем `github`. Поэтому повторы никогда не создают GitHub issue/PR; публикация проверяется отдельным живым проходом.
- Изоляция на попытку:
  1. Новая рабочая копия Git (`create_workspace` клонирует репозиторий в уникальный каталог `var/workspaces/run-<random>/app` или инициализирует новый репозиторий из `files` и ставит пакеты из офлайн pnpm store). В начале `baseSha` совпадает с исходным коммитом.
  2. Чистая БД и процессы приложения: каждый запуск `verify_application` создаёт новый пустой `DATA_DIR` (`tempfile.mkdtemp(prefix="data-", dir=work.home)`) и новый свободный порт, а по завершении убивает всю группу процессов и удаляет `data_dir`.
  3. Чистое состояние агента: каталог попытки `out/attempts/<caseId>-<repeat>` удаляется перед стартом, `statePath` указывает на новый `state.json` внутри этого каталога; новый объект модели (`create_model`) с новым счётчиком обращений создаётся внутри каждого `run_pipeline`. Разметка `label` не передаётся в `run_pipeline`.
- Бюджеты: исчерпание `maxAttempts` переводит `stop` в `ATTEMPT_BUDGET`, времени — в `TIME_BUDGET`, ходов модели — в `MODEL_BUDGET`. Новые попытки после исчерпания не стартуют; уже выполненные строки **не удаляются и остаются в знаменателе** `count`/`rows` (неуспех оценивается как `grade.success=false`). Каждая попытка также ограничена внутренним `config.maxModelCalls` и `asyncio.wait_for` по времени стенки.
- Checkpoint: после каждой сохранённой попытки файл `suite.json` перезаписывается атомарно (`os.replace` временного файла). Итоговое поле `checkpoint` — это **перечитанный с диска** JSON того файла после последней сохранённой попытки (те же поля выхода, кроме самого `checkpoint`, `rows` содержит накопленные строки). Частичный отчёт читается с диска в любой момент остановки.
- Версии и затраты: в выходе фиксируются `version`, `agentVersion` (SHA кода агента), `model`, `configHash`, `corpusHash`, `labelsHash`, `graderHash` (хеш кода грейдера `evals.py`); в `run` каждой строки — `baseSha`, `toolsHash` этапов, `configHash`, `inputHash`, `durationMs`, `inputTokens`/`outputTokens` этапов и `costUsd`. Неизвестные токены/стоимость сохраняются как `null` (`None`), ноль не подставляется. Подставные результаты имеют `run.mode="mock"` и `grade.eligible=false`/`success=false` — они исключены из качества настоящей модели и отклоняются операцией `compare` (`MOCK_IS_NOT_QUALITY`).

## Проверки автопроверки и собственных тестов

- Внешние 7 тестов образа `hexletprojects/agent_engineering_incident_evals_project_ru:latest` прогнаны локально в Docker Compose против нашего репозитория — все 7 прошли, включая `runs repairs from a clean base without publishing each repeat` (2 повтора, идентичный `baseSha` и `changedFiles`, отсутствие `publication`, `row.grade.eligible=false` при mock, ноль новых вызовов в журнале подставного GitHub) и `saves isolated suite attempts and a partial checkpoint` (`maxAttempts=1, repeats=2` → `ATTEMPT_BUDGET`, 1 строка и 1 строка в `checkpoint`).
- Собственные unit-тесты `tests/test_evals.py` дополнительно проверяют: удаление `github`, принудительный `dryRun=True`, отсутствие `label` во входе модели, отсутствие старого `state.json` перед попыткой, остановки по `maxDurationMs` (`TIME_BUDGET`) и `max_model_turns` (`MODEL_BUDGET`) и атомарное чтение `suite.json`.

## Наблюдение изоляции на живых попытках (серия `exp1-base`, живая модель)

В серии `exp1-base` завершено и сохранено на диск в чекпоинт **`9` попыток**, общий `stop` чекпоинта: `COMPLETE`.

- Различных `baseSha` у всех попыток: `1` (единый исходный коммит приложения `f8fd259134bd2a25b5b281cfe7bfd826828c49fd`).
- Различных `verification.runId` (каждый уникален при новом запуске приложения с чистой базой): `9` из 9 строк с верификацией.
- Изолированных каталогов попыток `attempts/<caseId>-<repeat>` на диске с независимым `state.json`: 9 (`cart-repair-base-0, cart-repair-base-1, cart-repair-base-2, order-repair-base-0, order-repair-base-1, order-repair-base-2, search-repair-base-0, search-repair-base-1, search-repair-base-2`).
- Одинаковые случаи в разных повторах давали независимые локальные коммиты (модель не переиспользовала рабочую копию предыдущего повтора): например для `search-repair-base` SHA `localCommitSha` по повторам = `['e98e0aa8048317d9fd0431a39c55ec76a4af4966', 'acf05eeaadad1aa998c28785d31f558945f6e9a2', '5982f37863c5570cba288bd3c700f9f01b44ea44']`.
- Проверка бюджета на живой модели из корпуса (`budget-turns-live` при `maxTurns=1`): `run.stop=TURN_BUDGET`, `grade.success=false` (см. `evals/results/runs/budget-turns-live.json`).
