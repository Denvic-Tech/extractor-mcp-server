# Проекты и планы

[Все команды](../mcp-methods.md) · [Сценарии применения](../use-cases.md)

- [Найти существующую выгрузку](#list_projects)
- [Настроить схему Kafka для строки проекта 1С](#kafka-project)
- [Изменить строку шаблона DCC](#kafka-schema)
- [Сверить сохранённое состояние](#verify_project_summary)
- [Прочитать параметры проекта](#verify_project)
- [Подготовить проект или изменение строки](#preview_project)
- [Проверить изменение свойств](#preview_project_properties)
- [Продолжить сценарий или проверить план](#get_project_plan)
- [Сохранить новый проект](#create_project)
- [Изменить существующий проект](#update_project)

В блоке MCP показаны аргументы инструмента с именем из заголовка. Для CLI используйте команду в активированном окружении. Замените примеры имён и идентификаторов значениями из своей установки.

Команды с пометкой **Запись** меняют данные или запускают действия в 1С. Сначала согласуйте действие. Для каждого нового запроса записи подготовьте собственный UUID и сохраните его до отправки.

## list_projects

**Найти существующую выгрузку.** Возвращает доступные в выбранной базе имена проектов.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |
| `include_kafka_schemas` | `--include-kafka-schemas` | логический | `false` | Включить настройки Kafka по строкам. Без флага возвращаются только имена проектов. |

**MCP**

```json
{"base_id":"erp"}
```

**CLI**

```powershell
extractor1c list_projects --base-id erp --json
```

Выберите точное имя и вызовите `verify_project_summary`. GUID проекта берите из `projectRef`. Если имена неоднозначны, уточните их в 1С.

## verify_project_summary

**Сверить сохранённое состояние.** Возвращает краткую сводку по проекту или одной таблице. Используйте после записи, если встроенная сверка недоступна.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_name` | `--project-name` | строка | обязательно | Точное имя проекта из `list_projects`. |
| `table_name` | `--table-name` | строка | `""` | Ограничить сводку выбранной таблицей приёмника. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |
| `include_guid_fields` | `--include-guid-fields` | флаг | `false` | Включить сопоставления GUID в сводку. |

**MCP**

```json
{"base_id":"erp","project_name":"Курсы"}
```

**CLI**

```powershell
extractor1c verify_project_summary --base-id erp --project-name Курсы --json
```

Проверьте таблицы и строки. Для дальнейших изменений сохраните короткий `stateToken`, для операций с задачами используйте `projectRef`. Полное сопоставление доступно через `verify_project` с `details=true`.

## verify_project

**Прочитать параметры проекта.** При запросе подробностей возвращает сохранённые строки, поля и сопоставления. Удобно перед изменением состава проекта.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `project_name` | `--project-name` | строка | для проекта 1С | Точное имя проекта из `list_projects`. |
| `row` | `--row` | объект | для шаблона DCC | Вместо имени передайте `projectId` и `rowIdentifier`. См. [схемы Kafka](#kafka-schema). |
| `details` | `--details` | флаг | `false` | Вернуть подробный результат вместо компактной сводки. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","project_name":"Курсы","details":true}
```

**CLI**

```powershell
extractor1c verify_project --base-id erp --project-name Курсы --details --json
```

Сохраните `projectRef` для запуска и `stateToken` для изменения. Передайте токен без преобразования в `expectedState`. Если проект изменился, перечитайте его и пересмотрите правку.

## preview_project

Для [настройки схемы строки Kafka в шаблоне DCC](#kafka-schema) передайте структуру с `receiverSettings` в `definition`.

Для CSV в S3 передавайте `s3Partitions` в определении строки или в изменении
по `currentTableName`. См. [правила партиций и получение схемы проекта](s3-csv.md).


**Подготовить проект или изменение строки.** Проверяет определение и готовит план. Можно передать объект 1С, группу строк, готовый запрос или изменение сохранённой строки. Для начала диалога передайте `definition` и `scenario`, для ответа на вопрос используйте выданный `reply`.

Для обычного плана укажите `definition`. При использовании `scenario` выбор снимка выполняется автоматически, параметр `metadata_snapshot_id` исключите.

Для одиночного объекта пропустите `tableName`, если нужно использовать настройки именования базы. При способе «Имя» MCP формирует имя по метаданным и настройкам Э1С, при `SQL` получает имя хранения. Точное имя, переданное в `tableName`, сохраняется.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `definition` | `--definition` | объект | по ситуации | Определение проекта или изменения строки. Можно опустить при продолжении сценария. |
| `metadata_snapshot_id` | `--metadata-snapshot-id` | строка | по ситуации | Идентификатор снимка DCC для проверки метаданных проекта. |
| `scenario` | `--scenario` | объект | по ситуации | При старте задайте известные решения. Для продолжения передайте `scenarioId`, актуальную `revision` и выбранный `choice`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

В примере сервер предложит варианты сегментации для объектной строки. Передайте
объект аргументов в MCP или сохраните его в `preview_project.json` в UTF-8 для CLI.

```json
{
  "base_id": "erp",
  "definition": {
    "projectName": "Курсы",
    "object": "Справочник.Валюты",
    "tableName": "currencies"
  },
  "scenario": {"selectSegments": true}
}
```

**CLI**

```powershell
extractor1c preview_project --input preview_project.json --json
```

Проверьте `decision`, блокировки и выбор подключения. Для разрешённого плана сохраните `planId` и `expiresAt`. В диалоге сохраняйте `scenarioId`, `revision` и выбранный ID из `choices`. Следуйте `nextCall` в пределах разрешённых действий. [Проект из нескольких источников](../group-projects.md).

## preview_project_properties

**Проверить изменение свойств.** Принимает текущий токен проекта и минимум одно изменение. Подходит для комментария, отключения проекта и настроек формирования полей.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `update` | `--update` | объект | обязательно | Объект с `projectName`, `expectedState` и изменениями `comment`, `disabled`, `includeGuids` или `includeMetadataTypes`. |
| `scenario` | `--scenario` | объект | по ситуации | При старте задайте известные решения. Для продолжения передайте `scenarioId`, актуальную `revision` и выбранный `choice`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

Для MCP передайте этот объект аргументов. Для CLI сохраните его в `preview_project_properties.json` в UTF-8.

```json
{
  "base_id": "erp",
  "update": {
    "projectName": "Курсы",
    "expectedState": "STATE_TOKEN",
    "comment": "Валюты для отчёта"
  }
}
```

**CLI**

```powershell
extractor1c preview_project_properties --input preview_project_properties.json --json
```

Проверьте соответствие состояния и предложенные изменения. Передайте согласованный `planId` в `update_project`. При конфликте заново прочитайте `verify_project_summary`.

## get_project_plan

**Продолжить сценарий или проверить план.** Принимает идентификатор плана или значение `scenarioId` с префиксом `scenario:`. Для полей предпросмотра проекта поддерживает страницы.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | обязательно | Значение `planId` или `scenarioId` из предыдущего ответа. |
| `cursor` | `--cursor` | целое | `0` | Смещение от нуля. Для продолжения берите `nextCursor`. |
| `limit` | `--limit` | целое | `100` | Размер страницы от 1 до 200. |
| `details` | `--details` | флаг | `false` | Вернуть подробный результат вместо компактной сводки. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec14","details":true}
```

**CLI**

```powershell
extractor1c get_project_plan --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec14 --details --json
```

Проверьте `action`, `summary`, `decision` и срок действия. В режиме `details` читайте `fields.nextCursor`, если выдана страница. Для использованного плана возьмите `operationId` и вызовите `get_operation_status`. Для сценария смотрите `reply` или `nextCall`.

## create_project

**Запись.** **Сохранить новый проект.** Применяет согласованный план создания. Для SQL с `direct_sql_operations` допускается прямая передача `definition`. Для S3 (CSV или Parquet), Kafka, AMQP и 1С Шины обязателен план.

Передайте ровно один параметр из пары `plan_id` и `definition`. Прямой вызов доступен для SQL с `direct_sql_operations`. Для S3 (CSV или Parquet), Kafka, AMQP и 1С Шины используйте план.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | по ситуации | Идентификатор согласованного плана именно этого действия. |
| `operation_id` | `--operation-id` | строка | обязательно | Новый UUID на одно действие. При повторном чтении или сверке сохраняйте исходный UUID. |
| `definition` | `--definition` | объект | по ситуации | Определение проекта с `projectName`, источником и `tableName` либо массивом `rows`. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec11","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd121"}
```

**CLI**

```powershell
extractor1c create_project --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec11 --operation-id ae212548-27e0-4305-b5dc-c921a25dd121 --json
```

Проверьте `result.projectRef`, `result.verification` и `replayed`. Если сверка недоступна, прочитайте `verify_project_summary`. Выгрузка и инициализация запускаются отдельными командами.

## update_project

Для [сохранённого шаблона DCC](#kafka-schema) поддерживается структура `change.receiverSettings`. Правила ниже относятся к записи проекта через API 1С.

**Запись.** **Изменить существующий проект.** Применяет согласованный план правки. Прямой SQL-вызов с `change` требует `direct_sql_operations` и свежего `expectedState`. Для `fieldChanges` требуется `field_mapping`, для смены таблицы `receiverChange` нужны `receiver_change` и план.

Передайте ровно один параметр из пары `plan_id` и `change`. Прямой вызов доступен для SQL с `direct_sql_operations`. Для S3 (CSV или Parquet), Kafka, AMQP и 1С Шины используйте план.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `plan_id` | `--plan-id` | строка | по ситуации | Идентификатор согласованного плана именно этого действия. |
| `operation_id` | `--operation-id` | строка | обязательно | Новый UUID на одно действие. При повторном чтении или сверке сохраняйте исходный UUID. |
| `change` | `--change` | объект | по ситуации | Изменение с `projectName` и `expectedState` из последней проверки проекта. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

**MCP**

```json
{"base_id":"erp","plan_id":"35e23f81-5ab0-4514-a4a1-e013ea08ec12","operation_id":"ae212548-27e0-4305-b5dc-c921a25dd122"}
```

**CLI**

```powershell
extractor1c update_project --base-id erp --plan-id 35e23f81-5ab0-4514-a4a1-e013ea08ec12 --operation-id ae212548-27e0-4305-b5dc-c921a25dd122 --json
```

Проверьте `result.verification` и новый `stateToken` в результате. При расхождениях прочитайте проект и проверьте схему приёмника. [Изменение SQL-выгрузки](../mcp-methods.md#изменение-сохранённой-sql-выгрузки).

<a id="kafka-project"></a>

## Настройки Kafka в проекте 1С

Выберите базу и проверьте [совместимость](../mcp-server.md). При создании проекта
укажите настройки в `definition` для единственной строки или в каждом нужном
элементе `rows`. В JSON-шаблоне MCP сохраните `schemaVersion` равным `1`.

| Параметр строки | Назначение |
| --- | --- |
| `valueSubject` | Имя субъекта значения в Schema Registry, например `orders-value` |
| `valueSchemaType` | Тип схемы `AVRO`, `JSON` или `NONE` |
| `valueSubjectCompatibility` | Режим `NONE`, `BACKWARD`, `FORWARD`, `FULL` или один из трёх последних с суффиксом `_TRANSITIVE` |

Чтобы прочитать настройки через MCP, вызовите `list_projects` с аргументами
`{"base_id":"erp","include_kafka_schemas":true}`. Через CLI выполните команду

```powershell
extractor1c list_projects --base-id erp --include-kafka-schemas --json
```

Для изменения существующей строки вызовите `verify_project_summary`.
Возьмите `stateToken` и числовой `rowIdentifier` из ответа, даже если строка
одна. Передайте их в `preview_project`. Пример меняет только субъект.

```json
{
  "base_id": "erp",
  "definition": {
    "projectName": "Заказы",
    "expectedState": "<stateToken>",
    "rowIdentifier": 7,
    "valueSubject": "orders-value"
  }
}
```

Сверьте строку и настройки в плане. Если `approved` равно `true`, вызовите
`update_project` с полученным `plan_id` и новым `operation_id`. При конфликте
обновите состояние и подготовьте план заново. Пропущенные параметры сохраняются.
Не передавайте `null`, `directSql` или `fieldChanges` в этом изменении.

Повторно прочитайте проект. Проверяйте существование топика и регистрацию
субъекта в целевом SR по отдельности. При импорте шаблона 1С для существующего
топика с отсутствующим субъектом проверьте появление схемы до выгрузки.
Если схема подготовлена заранее, сверьте её ID и версию до и после импорта.

<a id="kafka-schema"></a>

## Схема Kafka в существующем шаблоне DCC

Используйте транспорт DCC и одну базу для всех вызовов. Укажите UUID проекта DCC и число из поля `ИдентификаторСтроки`. У нескольких строк может быть один топик. В примерах замените идентификаторы и версии своими.

**Чтение через verify_project**

```json
{"row":{"projectId":"8aff922e-a769-41ab-ae8c-55e38d00d812","rowIdentifier":7}}
```

```powershell
extractor1c verify_project --row '{"projectId":"8aff922e-a769-41ab-ae8c-55e38d00d812","rowIdentifier":7}' --json
```

**Проверка через preview_project**

Передайте в `expectedVersion` значение `version` из предыдущего ответа. Предпросмотр читает настройки и проверяет версию. При сохранении DCC проверяет схему парсером Avro.

```json
{
  "definition": {
    "projectId": "8aff922e-a769-41ab-ae8c-55e38d00d812",
    "rowIdentifier": 7,
    "expectedVersion": 3,
    "receiverSettings": {
      "valueSubject": "orders-value",
      "valueSchemaType": "AVRO",
      "valueSchema": "{\"type\":\"record\",\"name\":\"Order\",\"fields\":[{\"name\":\"id\",\"type\":\"long\"}]}"
    },
    "triggerUpdate": false
  }
}
```

Сохраните этот JSON в `preview.json`.

```powershell
extractor1c preview_project --input preview.json --json
```

**Запись через update_project**

Передайте возвращённый `planId` как `plan_id`. Для новой операции создайте UUID, для повтора сохраните прежний.

```json
{"plan_id":"fb33cabc-39d2-48f3-9542-c4e466e72b14","operation_id":"432acb73-0c31-4609-ac87-f73924640680"}
```

```powershell
extractor1c update_project --plan-id fb33cabc-39d2-48f3-9542-c4e466e72b14 --operation-id 432acb73-0c31-4609-ac87-f73924640680 --json
```

Вместо `plan_id` можно передать в `change` содержимое `definition`. Указывайте только изменяемые поля в `receiverSettings`. В результате проверьте `result.new_version` и `result.update.triggered`. Для отправки задачи Update укажите `triggerUpdate: true`. По умолчанию меняется только шаблон DCC. При изменении привязки DCC обнуляет ID и версию схемы. Команда не регистрирует схему в Schema Registry.
