# Команды MCP и CLI

В обоих режимах доступны 40 операций. В MCP имя из таблицы передаётся как
имя инструмента. В CLI оно следует за `extractor1c`. Выберите раздел или
откройте [сценарии применения](use-cases.md).

- [Подключение и навыки](commands/access.md) (7)
- [Поиск и анализ метаданных](commands/metadata.md) (6)
- [Проекты и планы](commands/projects.md) (8)
- [CSV в S3](commands/s3-csv.md) (4)
- [Шаблоны проектов](commands/templates.md) (3)
- [Очередь, выгрузка и контроль](commands/execution.md) (9)
- [Расписание](commands/schedule.md) (3)

## Как читать справочник

Например, для проверки базы в MCP вызовите `readiness` с аргументами
`{"base_id":"erp","expected_transport":"direct_http"}`. В CLI используйте
`extractor1c readiness --route web --base-id erp --expected-transport direct_http`.
Указывайте параметры после имени команды. В JSON сохраняйте подчёркивания,
в именах флагов заменяйте их на дефисы. Для вложенных объектов удобно использовать
`--input файл.json`. Если в примере указан `--input`, сохраните в файл JSON
из блока MCP этой же команды.

Список установленной версии показывает `tools/list` в MCP или
`extractor1c --help` в CLI. Для точных типов вложенных полей откройте
`inputSchema` инструмента либо выполните `extractor1c ИМЯ --schema`.
[Коды завершения и вывод CLI](cli.md#интерфейс-для-агента).

## Указатель команд

| Команда | Задача | Действие в 1С |
| --- | --- | --- |
| [`health`](commands/access.md#health) | Проверить настройки установки | Чтение или проверка |
| [`list_skills`](commands/access.md#list_skills) | Найти инструкции для агента | Чтение или проверка |
| [`get_skill`](commands/access.md#get_skill) | Прочитать навык или раздел справки | Чтение или проверка |
| [`list_bases`](commands/access.md#list_bases) | Выбрать базу | Чтение или проверка |
| [`readiness`](commands/access.md#readiness) | Проверить доступ к 1С | Чтение или проверка |
| [`get_extractor_settings`](commands/access.md#get_extractor_settings) | Узнать настройки по умолчанию | Чтение или проверка |
| [`list_connections`](commands/access.md#list_connections) | Выбрать приёмник данных | Чтение или проверка |
| [`search_metadata`](commands/metadata.md#search_metadata) | Найти объект по части имени | Чтение или проверка |
| [`describe_object_fields`](commands/metadata.md#describe_object_fields) | Подобрать поля и сегментацию | Чтение или проверка |
| [`describe_object`](commands/metadata.md#describe_object) | Описать объект или посчитать строки | Чтение или проверка |
| [`list_metadata`](commands/metadata.md#list_metadata) | Получить полный каталог объектов | Чтение или проверка |
| [`get_metadata_snapshot`](commands/metadata.md#get_metadata_snapshot) | Зафиксировать снимок DCC | Чтение или проверка |
| [`analyze_reference_graph`](commands/metadata.md#analyze_reference_graph) | Раскрыть связанные объекты | Чтение или проверка |
| [`list_projects`](commands/projects.md#list_projects) | Найти выгрузку и при необходимости [получить настройки Kafka](commands/projects.md#kafka-project) | Чтение или проверка |
| [`verify_project_summary`](commands/projects.md#verify_project_summary) | Сверить сохранённое состояние | Чтение или проверка |
| [`verify_project`](commands/projects.md#verify_project) | Прочитать параметры проекта | Чтение или проверка |
| [`preview_project`](commands/projects.md#preview_project) | Подготовить проект или изменение строки | Чтение или проверка |
| [`preview_project_properties`](commands/projects.md#preview_project_properties) | Проверить изменение свойств | Чтение или проверка |
| [`get_project_plan`](commands/projects.md#get_project_plan) | Продолжить сценарий или проверить план | Чтение или проверка |
| [`create_project`](commands/projects.md#create_project) | Сохранить новый проект | Запись |
| [`update_project`](commands/projects.md#update_project) | Изменить существующий проект | Запись |
| [`get_s3_csv_connection`](commands/s3-csv.md#get_s3_csv_connection) | Прочитать настройки CSV в S3 | Чтение или проверка |
| [`preview_s3_csv_connection`](commands/s3-csv.md#preview_s3_csv_connection) | Проверить изменение общего подключения | Чтение или проверка |
| [`set_s3_csv_connection`](commands/s3-csv.md#set_s3_csv_connection) | Сохранить настройки общего подключения | Запись |
| [`preview_s3_csv`](commands/s3-csv.md#preview_s3_csv) | Проверить пути и получить схему проекта | Чтение или проверка |
| [`get_project_template_schema`](commands/templates.md#get_project_template_schema) | Получить схему шаблона | Чтение или проверка |
| [`validate_project_template`](commands/templates.md#validate_project_template) | Проверить шаблон локально | Чтение или проверка |
| [`preview_project_template`](commands/templates.md#preview_project_template) | Проверить шаблон в выбранной базе | Чтение или проверка |
| [`preview_project_initialization`](commands/execution.md#preview_project_initialization) | Оценить подготовку очереди | Чтение или проверка |
| [`initialize_project_queue`](commands/execution.md#initialize_project_queue) | Запустить инициализацию | Запись |
| [`preview_project_export`](commands/execution.md#preview_project_export) | Проверить готовность к запуску | Чтение или проверка |
| [`start_project_export`](commands/execution.md#start_project_export) | Запустить выгрузку | Запись |
| [`get_operation_status`](commands/execution.md#get_operation_status) | Восстановить результат запроса | Чтение или проверка |
| [`get_project_export_status`](commands/execution.md#get_project_export_status) | Дождаться результата задачи | Чтение или проверка |
| [`inspect_project_receiver`](commands/execution.md#inspect_project_receiver) | Проверить таблицу приёмника | Чтение или проверка |
| [`preview_project_export_cancellation`](commands/execution.md#preview_project_export_cancellation) | Проверить возможность остановки | Чтение или проверка |
| [`cancel_project_export`](commands/execution.md#cancel_project_export) | Запросить остановку | Запись |
| [`get_project_schedule`](commands/schedule.md#get_project_schedule) | Прочитать расписание | Чтение или проверка |
| [`preview_project_schedule`](commands/schedule.md#preview_project_schedule) | Подготовить изменение расписания | Чтение или проверка |
| [`set_project_schedule`](commands/schedule.md#set_project_schedule) | Применить расписание | Запись |

## Настройки выбранной базы

Перед работой с базой сверяйте настройки подключения через `health` и
`list_bases`. Агент передаёт `base_id` и `expected_transport` во все вызовы
к базе. При несовпадении `expected_transport` с настройками экземпляра MCP
отклоняет запрос до обращения к базе. Параметр допускает `direct_http` и `dcc`,
требует явный `base_id` при передаче и остаётся необязательным для ранее
подключённых клиентов. `readiness` возвращает `baseId`, `transport` и
возможности методов 1С.

В CLI для всех команд с `--base-id` доступен флаг `--expected-transport`.
Параметр `--route` выбирает маршрут, а `--expected-transport` проверяет его до
обращения к базе. Для `--route web` укажите `direct_http`, для `--route dcc` укажите `dcc`.

Перед подготовкой проекта через прямой HTTP или DCC прочитайте
`get_extractor_settings(base_id="...")`. Ответ `settings` содержит действующие
значения общих настроек. Это общие настройки, а не сохранённые
настройки конкретного проекта; инструмент ничего не изменяет.

При прямом подключении логический маршрут EPA `settings/get` использует существующий HTTP-адрес
`service/readiness` с телом `{"extractorSettings": true}`. Обычный запрос
`readiness` с пустым телом сохраняет прежнее поведение. Требуется обновить
модуль `EPA_Projects` в 1С с capability `extractor_settings`; одного обновления
MCP для прямого HTTP недостаточно.

Через DCC инструмент читает `data.settings` выбранного коннектора запросом
`GET /api/v2/connectors/{id}`. Экстрактор передаёт эти настройки при регистрации
и обмене через `POST /api/v2/connectors/`. Задача в 1С не создаётся;
capability `extractor_settings` для этого пути не требуется. Ответ содержит
`source.type=dcc_connector`, `source.connectorId` и `source.timestamp` - время
сообщения коннектора, а не время живого чтения базы. Значения могут отставать
от текущих настроек 1С; для обновления выполните штатный обмен Экстрактора с DCC.
Если время отсутствует, `timestamp` равен `null`; свежесть не подтверждена.

Состав и типы значений `settings` задаёт Экстрактор. MCP принимает любой набор
настроек в этом JSON-объекте и сохраняет полученные типы значений. По именам
ключей MCP дополнительно исключает данные учётных записей, пароли, токены,
ключи доступа и строки соединения, в том числе из старых снимков DCC.
MCP исключает `ПользовательскиеДанные` из ответа `get_extractor_settings`.
При создании проекта по объекту вычисляемые поля формирует Экстрактор по
настройкам базы. При явном `selectedFields` имена нужных полей берите
из предварительного просмотра.

При создании проекта с `extractor_settings_full` передавайте `includeGuids` и
`includeMetadataTypes` для явного переопределения. Если флаги опущены, EPA
использует настройки базы. Для создания на старой EPA передайте оба флага явно
или обновите EPA.

## Изменение сохранённой SQL-выгрузки

Для добавления реквизита по ссылке, например `Владелец.Наименование`, выберите
строку по `rowIdentifier` и передайте свежий `expectedState`. В `fieldChanges`
укажите путь `source`, новое имя колонки `target` и `add: true`. В `readiness`
проверьте возможности `field_mapping`, `field_selection` и `field_selection_paths`.
После записи MCP проверяет сохранённое сопоставление с учётом псевдонима,
который присвоила 1С. Значения в уже выгруженных строках появятся после
повторной выгрузки этих строк.

Для смены таблицы приёмника проверьте `receiver_change` и вызовите
`preview_project` с `receiverChange`. Если целевая таблица уже существует,
её пересоздание удалит данные. Получите явное согласие, затем сформируйте новый
план с `recreateExisting: true` и `expectedTableExists: true`. Передайте
полученный `plan_id` в `update_project` и проверьте схему приёмника.
Настройки строки и прежняя таблица сохраняются.

Для маршрута DCC нужна поддержка соответствующего запроса в схеме DCC
и указанная возможность в API 1С.

[Примеры изменений сохранённых полей](../../mcp/skills/extractor1c/references/10-mcp-projects.md#изменение-сохранённых-полей)
· [Смена таблицы назначения](../../mcp/skills/extractor1c/references/10-mcp-projects.md#смена-таблицы-назначения-сохранённой-строки).

### Имена таблиц и колонок

В `tableName`, `currentTableName`, `columnNames`, `guidColumnNames` и
`fieldChanges[].target` можно использовать буквы разных алфавитов, цифры,
подчёркивания, точки, внутренние пробелы и дефисы. Предел MCP составляет
100 символов. СУБД может ограничивать длину в байтах. Сохраняйте регистр
и передавайте имя без SQL-кавычек. Исключите пустые части между точками,
пробелы и дефисы на краях частей и двойной дефис.

Например, для добавления поля в `fieldChanges` передайте
`{"source":"КодПоОКАТО","target":"КодПоОКАТО","add":true}`. Если поле уже
есть в сопоставлении и исключено из выгрузки, передайте
`{"source":"КодПоОКАТО","noExport":false}`.

Подпись `ext_dwh.Организации` в проверке может содержать имя базы. Если имя
таблицы в строке равно `Организации`, схема строки пуста, а в подключении
PostgreSQL задана схема `ext_b`, физический адрес будет `"ext_b"."Организации"`.
Сверьте его через `inspect_project_receiver` с `project_guid` из `projectRef`
и `checks` со значением `["schema"]`. Используйте возвращённый числовой
`rowIdentifier`, если проверка однострочного проекта не вернула идентификатор.
Не добавляйте схему в `tableName`. Точка входит в буквальное имя таблицы.

## Выполнение операций

Прямые SQL-операции доступны при capability `direct_sql_operations` и поддержке
прямых аргументов в установленной версии. Для S3/Parquet, Kafka, AMQP и 1С Шины требуется preview
и его `plan_id`. Для записи нужен уникальный UUID `operation_id`; при неопределённом
результате проверяйте исходную операцию, не повторяйте действие с новым ID.
Создание проекта, инициализация очереди, запуск выгрузки и включение расписания —
отдельные действия. Чтение приёмника само по себе не подтверждает равенство источнику;
`typeComparison:"unknown"` не подтверждает совпадение типов. Статус `idle` без
`taskId` не означает успешно завершённую выгрузку.

При частичной записи проекта с ошибкой создания таблицы ответ содержит
`ok: false`, `projectRef` и доступную диагностику 1С. Поля
`errorId`, `errorDetails`, `errorDetailsRedacted` и `errorDetailsTruncated`
доступны в результате записи и при чтении этой же операции через
`get_operation_status`, когда 1С их вернула. Чувствительное описание
маскируется, а `errorId` позволяет найти запись в журнале регистрации 1С.
Флаги маскировки и усечения могут прийти без текста ошибки.
При `verification.nextAction: inspect_project_receiver` сверьте схему таблицы
в приёмнике. Если нужно восстановить исходный ответ, вызовите
`get_operation_status` с прежним `operation_id`. Устраните ошибку и подтвердите
готовность таблицы перед инициализацией очереди или выгрузкой.

[Примеры запросов и действий агента](../../mcp/skills/extractor1c/references/25-prompt-examples.md).
