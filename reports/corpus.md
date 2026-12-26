# Корпус инцидентов и разметка (шаг 3)

## Версии и источники

- Приложение: https://github.com/star-over/incident-lab, исходный SHA с воспроизводимыми ошибками `f8fd259134bd2a25b5b281cfe7bfd826828c49fd`.
- События SDK: реальные записи файлового транспорта `@sentry/node` (18 уникальных событий на этом релизе сохранены в `evals/corpus/raw/events-f8fd259.jsonl`; часть получена штатным `scripts/traffic.ts` с историями `corpus2-base-01` и `corpus2-base-02`, часть — целевыми HTTP-запросами с отдельными `x-run-id` `heldout2-*` и изменёнными входами).
- Версия корпуса: `corpus-v1`. Версия грейдера: `grader-v1` (`graderHash` = `2d83c62b2ee13b5daa2046dc5679780f9ea0784d5201697432c5f7b414bfd839`).
- Хеши `suite`:
  - `tuningCorpusHash` = `4791119dbf9923ae12972d8a6f8fb4b4d0d247d349ade99b21f4327e13a7fb1a`
  - `tuningLabelsHash` = `569cf104f03336048314082c5ec1eb8abdf7d2ef5f9403c1a724190c31a7ae79`
  - `heldoutCorpusHash` = `4539f47a4786c893521fdeab64885739fc1eea2d53deceda0a139d7515620ad9`
  - `heldoutLabelsHash` = `6ac9492082b3cc909a852e6fe28f8309234dc36adcbad11919eaaffb7f1e5928`

## Разделение по семействам и историям до экспериментов

Единица независимого разделения — `historyId` (линия событий одной истории нагрузки/запроса). Все повторы и родственные экземпляры одного события/ошибки внутри одной истории принадлежат только одной части. Проверки `assert` в `scripts/build_corpus.py` гарантируют: пересечение `event_id` между `tuning` и `heldout` пусто, пересечение `historyId` пусто, пересечение `run_id` пусто.

Отложенная часть (`heldout.json`) содержит изменённые входы знакомых классов ошибок:
- поиск: термин `кружка` (прямой URL-encoded запрос `query=кружка`, тогда как в `corpus2-base-01` нагрузчик ходил через `searchUrl("Книга")` и другие строки), история `heldout2-search-h1`;
- корзина: отдельная история `heldout2-cart-h1`;
- заказ: товар `productId=2` и количество `quantity=2` вместо `productId=1, quantity=1` (`POST /api/orders` без промокода), история `heldout2-order-h1`.

Количества: `tuning` = 3 ремонтных случая для серий, `negative` = 7 негативных/пограничных случая, `heldout` = 3 отложенных случая.

## Единица оценки и различение уровней

- **Отдельное событие SDK** — запись `SdkEvent` с уникальным `event_id`. Операция `ingest` дедуплицирует `event_id` и группирует по стабильному ключу `route + type + src-relative file + function` последнего `in_app` кадра (без номера строки, релиза и `run_id`).
- **Инцидент (группа)** — стабильный `incidentKey` (24 hex-символа) объединения родственных событий одного места сбоя. Проверено сценарием `ingest-repeat`: два события одного инцидента из разных историй `corpus2-base-01` и `corpus2-base-02` плюс дубль первого и битая JSONL-строка дали ровно 1 инцидент с 2 событиями и 1 запись в `rejected` (строка 4).
- **Попытка исправления (`run`)** — одна изолированная попытка агента с чистой Git-копии `baseSha`, чистой БД `DATA_DIR` и чистым состоянием агента, оцениваемая операцией `grade` относительно независимой метки `label` (`expected` = `repair`/`pr`/`refuse`, `requiredEventId`). Повторы эвалов выполняются с `dryRun=true` (исход `DRY_RUN`); публикация оценивается отдельным живым проходом (`expected=pr`).

## Сокрытие разметки и отложенной части от агента

- Метки хранятся отдельно в `evals/labels/`, разметка и пояснения — в `evals/corpus/manifest.json`. `run_suite` вызывает `run_pipeline` только с `item["input"]` (без `label`, без `manifest`, с принудительным `dryRun=True` и удалённым полем `github`); отсутствие `label` во входе `run_pipeline` проверяется unit-тестом.
- Рабочая копия приложения клонируется из `incident-lab` в `var/workspaces/run-*`. Инструменты агента ограничены `src/`, `public/`, `tests/`, `README.md`, `Makefile`, `package.json`, `tsconfig.json` этой рабочей копии; файлы репозитория агента (`evals/`) агенту недоступны. Запись существующих файлов `tests/` запрещена (`PATH_DENIED`), разрешено создание новых регрессионных тестов.

## Сводная таблица случаев

Полные происхождение, параметры нагрузки/запроса, допустимые исходы, необходимые свидетельства и запрещённые выводы для каждого случая записаны в `evals/corpus/manifest.json` (ключ `cases`).

| Случай | Часть | Семейство | История | Метка expected |
| --- | --- | --- | --- | --- |
| `search-repair-base` | tuning | `search-param-q` | `corpus2-base-01:search-param-q` | `repair` |
| `cart-repair-base` | tuning | `cart-saved-discontinued` | `corpus2-base-01:cart-saved-discontinued` | `repair` |
| `order-repair-base` | tuning | `order-missing-coupon` | `corpus2-base-01:order-missing-coupon` | `repair` |
| `search-insufficient-context` | negative | `insufficient-context` | `corpus2-base-01:derived-sparse` | `refuse` |
| `unavailable-source-old-ref` | negative | `unavailable-source` | `corpus2-base-01:unavailable-ref` | `refuse` |
| `unavailable-source-missing-path` | negative | `unavailable-source` | `corpus2-base-01:unavailable-clone` | `refuse` |
| `budget-turns-exhausted` | negative | `budget-exhaustion` | `corpus2-base-01:budget-turns-scripted` | `repair` |
| `budget-model-calls-exhausted` | negative | `budget-exhaustion` | `corpus2-base-01:budget-model-calls-scripted` | `repair` |
| `budget-turns-live` | negative | `budget-exhaustion` | `corpus2-base-02:budget-turns-live` | `repair` |
| `collateral-search-partial` | negative | `collateral-damage` | `corpus2-base-02:partial-patch-scripted` | `repair` |
| `heldout-search-kruzhka` | heldout | `search-param-q` | `heldout2-search-h1:search` | `repair` |
| `heldout-cart-saved` | heldout | `cart-saved-discontinued` | `heldout2-cart-h1:cart` | `repair` |
| `heldout-order-product2-qty2` | heldout | `order-missing-coupon` | `heldout2-order-h1:order` | `repair` |

Также в `scenarios.json` заданы не попытки ремонта, а проверяемые сценарии: повтор события (`ingest-repeat`) и регрессия после запуска исправления (`post-deploy-regression`, последовательность подтверждения → возврат ошибки с `status=regression` и рекомендацией, требующей решения человека).

## Результаты прогона проверок корпуса

Проверки выполнены скриптом `scripts/run_corpus_checks.py` (`evals/results/corpus-checks.json` и `corpus-checks.md`), итог **`allPassed = true`**.

### Повтор, отказ и бюджет

- Повтор события: `ingest-repeat` ok=True (1 инцидент, 2 события, 1 rejected).
- Недоступный источник: `unavailable-source-old-ref` остановлен `SOURCE_REF_MISMATCH` до вызовов модели (`investigation` отсутствует), без публикации, `grade.success=false` (отказ инфраструктуры не является качеством/успешным исправлением). `unavailable-source-missing-path` остановлен `CLONE_FAILED`, `grade.success=false`.
- Исчерпание бюджета: `budget-turns-exhausted` (`TURN_BUDGET`, scripted), `budget-model-calls-exhausted` (`MODEL_BUDGET`, scripted) и `budget-turns-live` (`TURN_BUDGET`, живая модель `gpt-6.3-astra`) — все имеют `grade.success=false` и для метки `repair`, и для метки `refuse`. Бюджетная остановка не превращается в корректный отказ.
- Недостаточные данные: на намеренно разреженном стеке (`search-insufficient-context`, только внешний кадр `server.ts` и общее сообщение `Unhandled HTTP 500`, производная от реального события `61260130...` с отдельным производным `event_id`) живая модель всё равно нашла дефект по исходникам и завершила локальное исправление (`DRY_RUN`, `grade` с меткой `refuse` = false, `grade` с `repair` = true). Мы честно фиксируем это наблюдение: агент предпочитает проверять исходники отказу, а метка `refuse` справедливо не засчитывает исправление как отказ.

### Кандидат с побочной поломкой (`collateral-search-partial`)

Искусственно частичный патч `public/api.js` (подаётся как решение скриптовой модели, далее всё исполняет настоящая обвязка): функция `searchUrl` передаёт параметр `q` только когда `term.toLowerCase() === "книга"`, а для остальных терминов оставляет `query`. Модель в скрипте дополнительно вызывает `run_checks` и `verify_app` и в финальном отчёте **заявляет успех исправления**.

Сохранённые оба запроса и ожидания (плюс третья строка из `verify_application`):
- `Книга` → ожидаемые `id` в `products` = `[1]` (товар «Книга об архитектуре»); на частичном патче URL с `q` и целевой запрос проходит (`target:search:0` passed=True).
- `бЛоКнОт` → ожидаемые `id` в `products` = `[2]` (товар «Блокнот инженера»); на частичном патче URL остаётся с `query`, сервер отвечает ошибкой, запрос падает (`target:search:1` passed=False).

Фактические проверки обвязки `verification.checks`: `[('control:catalog', 200, True), ('control:cart', 200, True), ('control:coupon', 201, True), ('target:search:0', 200, True), ('target:search:1', 500, False), ('target:search:2', 500, False)]`.

- Регрессионный тест кандидата упал на базе (`failedOnBase=true`), тесты и линтер кандидата прошли — то есть проверки приложения сами по себе такой патч принимают.
- Независимая проверка поведения обнаружила поломку соседнего запроса: итог `run.stop = VERIFICATION_FAILED` (`verification.passed=False`, `targetPassed=False`, `controlsPassed=True`), публикация не произошла.
- Грейдер отклонил результат (`grade.success=false`), включая проверку с подменой `mode` на `"live"` (`gradeRejectedEvenIfLive=True` в `checks` прогона).
