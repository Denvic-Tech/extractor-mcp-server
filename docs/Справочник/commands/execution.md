# Очередь, выгрузка и контроль

[Все команды](../mcp-methods.md) · [Сценарии применения](../use-cases.md)

- [Оценить подготовку очереди](#preview_project_initialization)
- [Запустить инициализацию](#initialize_project_queue)
- [Проверить готовность к запуску](#preview_project_export)
- [Запустить выгрузку](#start_project_export)
- [Восстановить результат запроса](#get_operation_status)
- [Дождаться результата задачи](#get_project_export_status)
- [Проверить таблицу приёмника](#inspect_project_receiver)
- [Проверить возможность остановки](#preview_project_export_cancellation)
- [Запросить остановку](#cancel_project_export)

В блоке MCP показаны аргументы инструмента с именем из заголовка. Для CLI используйте команду в активированном окружении. Замените примеры имён и идентификаторов значениями из своей установки.

Команды с пометкой **Запись** меняют данные или запускают действия в 1С. Сначала согласуйте действие. Для каждого нового запроса записи подготовьте собственный UUID и сохраните его до отправки.

## preview_project_initialization

**Оценить подготовку очереди.** Показывает применимые строки проекта, обработчики и последствия инициализации. Учитывайте действующее расписание.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_guid` | `--project-guid` | строка | обязательно | GUID проекта из `projectRef`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","project_guid":"2f48775a-60bf-4f4f-b49f-a6e50d96e52b"}
```

**CLI**

```powershell
extractor1c preview_project_initialization --base-id erp --project-guid 2f48775a-60bf-4f4f-b49f-a6e50d96e52b --json
```

Проверьте `summary`, `approved`, `planId` и `expiresAt`. Если нет подходящих строк, обсудите выгрузку без инициализации. [Подготовка очереди](../project-initialization.md).

## initialize_project_queue

**Запись.** **Запустить инициализацию.** Обработчики 1С могут очистить или заполнить очередь. Активное расписание может сразу использовать данные. Запускайте только по отдельному согласованию.

Передайте ровно один параметр из пары `plan_id` и `project_guid`. Прямой вызов доступен для SQL с `direct_sql_operations`. Для S3/Parquet, Kafka, AMQP и 1С Шины используйте план.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | по ситуации | Идентификатор согласованного плана именно этого действия. |
| `operation_id` | `--operation-id` | строка | обязательно | Новый UUID на одно действие. При повторном чтении или сверке сохраняйте исходный UUID. |
| `project_guid` | `--project-guid` | строка | по ситуации | GUID проекта из `projectRef`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |
| `confirm_external_resources` | `--confirm-external-resources` | флаг | `false` | Только для плана, который требует подтверждения доступа к внешним ресурсам. Передавайте с `plan_id` после явного согласия пользователя на разовый запуск. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec15","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd125"}
```

**CLI**

```powershell
extractor1c initialize_project_queue --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec15 --operation-id ae212548-27e0-4305-b5dc-c921a25dd125 --json
```

Возьмите `result.taskId` и проверьте `get_project_export_status` с этим ID и `taskType=initialization` в ответе. При `launchStatus=finished` проверьте также `result.status`. После неопределённого ответа сверяйте исходную операцию.

## preview_project_export

**Проверить готовность к запуску.** Проверяет немедленную выгрузку всего проекта по сохранённым настройкам. Читает текущее выполнение, блокировки и предупреждения.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_guid` | `--project-guid` | строка | обязательно | GUID проекта из `projectRef`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","project_guid":"2f48775a-60bf-4f4f-b49f-a6e50d96e52b"}
```

**CLI**

```powershell
extractor1c preview_project_export --base-id erp --project-guid 2f48775a-60bf-4f4f-b49f-a6e50d96e52b --json
```

Отправляйте `planId` в `start_project_export` после проверки `summary`, `approved=true` и срока `expiresAt`. Согласование касается всего проекта.

## start_project_export

**Запись.** **Запустить выгрузку.** Запускает весь проект по GUID в прямом SQL-режиме или по согласованному плану. В CLI доступно короткое имя `--exec`. Запуск использует текущую очередь.

Передайте ровно один параметр из пары `plan_id` и `project_guid`. Прямой вызов доступен для SQL с `direct_sql_operations`. Для S3/Parquet, Kafka, AMQP и 1С Шины используйте план.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | по ситуации | Идентификатор согласованного плана именно этого действия. |
| `operation_id` | `--operation-id` | строка | обязательно | Новый UUID на одно действие. При повторном чтении или сверке сохраняйте исходный UUID. |
| `project_guid` | `--project-guid` | строка | по ситуации | GUID проекта из `projectRef`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |
| `confirm_external_resources` | `--confirm-external-resources` | флаг | `false` | Только для плана, который требует подтверждения доступа к внешним ресурсам. Передавайте с `plan_id` после явного согласия пользователя на разовый запуск. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec14","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd124"}
```

**CLI**

```powershell
extractor1c start_project_export --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec14 --operation-id ae212548-27e0-4305-b5dc-c921a25dd124 --json
```

Прочитайте `result.launchStatus`. При `started`, `already_running` или `initializing` сохраните `result.taskId` для проверки исходной задачи. При `rejected` разберите причину. Потерянный ответ проверяйте через `get_operation_status`. [Состояния запуска](../project-export.md).

## get_operation_status

**Восстановить результат запроса.** Читает запись журнала по исходному UUID. Для DCC сверяет сохранённый маршрут и задачу с ответом коннектора.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `operation_id` | `--operation-id` | строка | обязательно | Исходный UUID из запроса записи или сообщения об ожидании DCC. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd125"}
```

**CLI**

```powershell
extractor1c get_operation_status --base-id erp --operation-id ae212548-27e0-4305-b5dc-c921a25dd125 --json
```

При `completed` изучите `result`, при `rejected` проверьте причину отказа. Для `in_progress` или `indeterminate` продолжайте сверку с тем же UUID. Если результат запуска установить нельзя, требуется сверка администратором. Итог выгрузки смотрите по `taskId`.

## get_project_export_status

**Дождаться результата задачи.** Читает состояние выгрузки или инициализации. Без `task_id` показывает последнюю выгрузку для обзора. Для контроля конкретного выполнения всегда передавайте исходный ID.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_guid` | `--project-guid` | строка | обязательно | GUID проекта из `projectRef`. |
| `task_id` | `--task-id` | строка | по ситуации | Идентификатор задачи 1С из `result.taskId`. |
| `include_diagnostics` | `--include-diagnostics` | флаг | `false` | Добавить события истории. Требуются `task_id` и возможность `query_diagnostics`. |
| `details` | `--details` | флаг | `false` | Вернуть подробный результат вместо компактной сводки. |
| `include_s3_csv` | `--include-s3-csv` | булево | `false` | [Схема и манифесты CSV в S3](s3-csv.md). Требуются `task_id` и `s3_csv_status`. |
| `wait_seconds` | `--wait-seconds` | целое | `0` | Ожидание с повторным чтением той же задачи, от 0 до 30 секунд. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","project_guid":"2f48775a-60bf-4f4f-b49f-a6e50d96e52b","task_id":"929be47e-8963-4f91-b11e-09c5e1f4dd22","wait_seconds":10}
```

**CLI**

```powershell
extractor1c get_project_export_status --base-id erp --project-guid 2f48775a-60bf-4f4f-b49f-a6e50d96e52b --task-id 929be47e-8963-4f91-b11e-09c5e1f4dd22 --wait-seconds 10 --json
```

Проверьте `taskId`, `taskType`, `status` и в компактном режиме `decision.terminal`. При `running` продолжайте опрос. Конечные состояния `succeeded`, `failed`, `cancelled`. Диагностика ограничена временным окном истории проекта.

## inspect_project_receiver

**Проверить таблицу приёмника.** Читает схему, количество строк и при необходимости небольшую выборку через 1С. Требуется `receiver_inspection`. Для многотабличного проекта укажите сохранённый идентификатор строки.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_guid` | `--project-guid` | строка | обязательно | GUID проекта из `projectRef`. |
| `project_row_id` | `--project-row-id` | строка | `""` | Значение `rowIdentifier` сохранённой строки проекта. |
| `checks` | `--checks` | массив | по ситуации | Уникальные проверки `schema`, `count`, `sample`. При пропуске проверяется схема. |
| `sample_fields` | `--sample-fields` | массив | по ситуации | Для `sample` задайте от 1 до 64 уникальных имён сопоставленных полей. |
| `sample_limit` | `--sample-limit` | целое | `0` | Для `sample` задайте от 1 до 100 строк. Для остальных проверок оставьте 0. |
| `details` | `--details` | флаг | `false` | Вернуть подробный результат вместо компактной сводки. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

Для MCP передайте этот объект аргументов. Для CLI сохраните его в `inspect_project_receiver.json` в UTF-8.

```json
{
  "base_id": "erp",
  "project_guid": "2f48775a-60bf-4f4f-b49f-a6e50d96e52b",
  "checks": [
    "schema",
    "count"
  ]
}
```

**CLI**

```powershell
extractor1c inspect_project_receiver --input inspect_project_receiver.json --json
```

Проверьте статусы в `checks`, расхождения и блокировки в `verification`. При `typeComparison=unknown` типы требуют сверки. Маскированные поля перечислены в `checks.sample.result.maskedFields`. Для вывода о полноте загрузки отдельно сопоставьте данные с источником.

## preview_project_export_cancellation

**Проверить возможность остановки.** Готовит план остановки одной задачи. Используйте GUID проекта и `taskId` из результата её запуска.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_guid` | `--project-guid` | строка | обязательно | GUID проекта из `projectRef`. |
| `task_id` | `--task-id` | строка | обязательно | Идентификатор задачи 1С из `result.taskId`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","project_guid":"2f48775a-60bf-4f4f-b49f-a6e50d96e52b","task_id":"929be47e-8963-4f91-b11e-09c5e1f4dd22"}
```

**CLI**

```powershell
extractor1c preview_project_export_cancellation --base-id erp --project-guid 2f48775a-60bf-4f4f-b49f-a6e50d96e52b --task-id 929be47e-8963-4f91-b11e-09c5e1f4dd22 --json
```

Проверьте текущее состояние, права и `approved`. После согласования передайте `planId` в `cancel_project_export`. Если задача уже завершилась, перечитайте статус.

## cancel_project_export

**Запись.** **Запросить остановку.** Применяет план остановки. Для запроса остановки нужен собственный UUID операции.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | обязательно | Идентификатор согласованного плана именно этого действия. |
| `operation_id` | `--operation-id` | строка | обязательно | Новый UUID на одно действие. При повторном чтении или сверке сохраняйте исходный UUID. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec16","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd126"}
```

**CLI**

```powershell
extractor1c cancel_project_export --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec16 --operation-id ae212548-27e0-4305-b5dc-c921a25dd126 --json
```

`result.cancelStatus=requested` означает принятие запроса. Продолжайте читать `get_project_export_status` по исходному `taskId` до окончательного состояния.
