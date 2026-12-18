# Сценарии применения MCP и CLI

Связанные команды выполняйте в одной установке с тем же маршрутом, базой и пользователем. В каждой ссылке приведены параметры и примеры для обоих режимов.

| Задача | С чего начать |
| --- | --- |
| [Подключить агента](#подключить-агента) | Каталог навыков |
| [Проверить установку](#проверить-установку) | Базы и права |
| [Найти поля и оценить объём](#найти-поля-и-оценить-объём) | Метаданные |
| [Создать проект](#создать-проект) | Настройки, приёмник и план |
| [Применить шаблон](#применить-шаблон) | Локальная проверка |
| [Изменить проект](#изменить-проект) | Состояние и токен версии |
| [Запустить выгрузку](#запустить-выгрузку) | GUID проекта и UUID операции |
| [Восстановить результат после таймаута](#восстановить-результат-после-таймаута) | Исходный запрос |
| [Остановить задачу](#остановить-задачу) | Задача и план остановки |
| [Проверить приёмник](#проверить-приёмник) | Схема, количество и выборка |
| [Настроить расписание](#настроить-расписание) | Время и исполнитель |

## Подключить агента

1. Получите [каталог навыков](commands/access.md#list_skills). В CLI для этого достаточно `extractor1c list_skills --json`.
2. Прочитайте [стартовую инструкцию](commands/access.md#get_skill) для каждого применимого навыка. Для проектов Экстрактора дополнительно откройте `references/10-mcp-projects.md`.
3. Используйте `content` как Markdown. Дополнительные разделы выбирайте по задаче из `documents`. [Команды для PowerShell](user-skills.md#чтение-в-cli).

## Проверить установку

1. Проверьте [локальную конфигурацию](commands/access.md#health). Найдите рабочую базу в [списке баз](commands/access.md#list_bases).
2. Передайте её `baseId` в [проверку доступа](commands/access.md#readiness). Сверьте версии, возможности и доступность журнала.
3. Прочитайте [список проектов](commands/projects.md#list_projects). Если ожидались другие проекты, сверьте базу, маршрут и права пользователя.

В MCP для базы `erp` вызовите `readiness` с аргументами `{"base_id":"erp"}`. В консоли при прямом подключении выполните ту же проверку.

```text
extractor1c readiness --route web --base-id erp --json
```

## Найти поля и оценить объём

1. Для DCC получите [снимок](commands/metadata.md#get_metadata_snapshot) и сохраните его идентификатор. Для web сразу выполните [поиск объекта](commands/metadata.md#search_metadata). Если нужен весь каталог, запросите [полный список](commands/metadata.md#list_metadata).
2. По полному имени прочитайте [поля и типы](commands/metadata.md#describe_object_fields). Дочитайте страницы по `nextCursor`. Для реквизитов по ссылке раскройте [граф связей](commands/metadata.md#analyze_reference_graph).
3. Если нужно узнать число строк физической таблицы, проверьте наличие `metadata_source_count` и вызовите [подсчёт](commands/metadata.md#describe_object) с `count_only=true`.

```text
extractor1c search_metadata --base-id erp --query Валюты --json
extractor1c describe_object_fields --base-id erp --object Справочник.Валюты --json
extractor1c describe_object --base-id erp --object Справочник.Валюты --count-only --json
```

## Создать проект

1. Прочитайте [настройки Экстрактора](commands/access.md#get_extractor_settings) и выберите [подключение к приёмнику](commands/access.md#list_connections). Согласуйте источник, поля, таблицу и [сегментацию](project-segments.md).
2. Для проверки вызовите [предпросмотр проекта](commands/projects.md#preview_project). Для серверного выбора разбиения одной строки справочника опустите `segmentation` в её определении и передайте `scenario: {"selectSegments": true}` рядом с `definition`. Для источников, которым нужно указать сегменты в определении сразу, сначала согласуйте схему по метаданным. [Проверьте план](commands/projects.md#get_project_plan).
3. После согласования передайте `planId` и новый UUID в [создание проекта](commands/projects.md#create_project). Для SQL с `direct_sql_operations` можно сразу передать окончательное `definition` и UUID. Для S3/Parquet, Kafka, AMQP и 1С Шины нужен план.
4. Сверьте `result.verification` и перечитайте [проект с подробностями](commands/projects.md#verify_project). Проверьте поля, функции, роли и колонки сегментов. Сохраните GUID созданного проекта.

## Применить шаблон

1. Получите [схему шаблона](commands/templates.md#get_project_template_schema) и заполните `request`. Внутри укажите версию 1 и определение.
2. Выполните [локальную проверку](commands/templates.md#validate_project_template). Исправьте ошибки структуры до обращения к базе.
3. Передайте тот же объект в [предпросмотр шаблона](commands/templates.md#preview_project_template). Убедитесь, что подходящие поля и приёмник есть в целевой базе.
4. После согласования используйте выданный план в [создании проекта](commands/projects.md#create_project).

## Изменить проект

1. Прочитайте [проект с подробностями](commands/projects.md#verify_project). Перенесите свежий `stateToken` в `expectedState`.
2. Для комментария или активности подготовьте [изменение свойств](commands/projects.md#preview_project_properties). Для добавления строки, смены таблицы или изменения полей используйте [предпросмотр проекта](commands/projects.md#preview_project).
3. При добавлении строки согласуйте её [сегментацию](project-segments.md) до записи. Проверьте план и примените [изменение](commands/projects.md#update_project). При конфликте перечитайте состояние и пересмотрите правку. Перечитайте проект и сверьте новые настройки и схему таблицы.

## Запустить выгрузку

1. Найдите [проект](commands/projects.md#list_projects) и получите `projectRef` из [сводки](commands/projects.md#verify_project_summary).
2. Если отдельно согласовано заполнение очереди, проверьте [план инициализации](commands/execution.md#preview_project_initialization), [запустите подготовку](commands/execution.md#initialize_project_queue) и дождитесь её результата по собственному `taskId`. Для обычной выгрузки переходите к запуску.
3. Для SQL с `direct_sql_operations` можно передать GUID прямо в [запуск](commands/execution.md#start_project_export). Для остальных приёмников сначала проверьте [план выгрузки](commands/execution.md#preview_project_export). Каждому действию присвойте отдельный UUID.
4. Сохраните `result.taskId`. Проверяйте [эту задачу](commands/execution.md#get_project_export_status) до конечного статуса. В случае `succeeded` переходите к проверке приёмника. [Пример запуска в PowerShell](cli.md#запуск-и-проверка-выгрузки).

## Восстановить результат после таймаута

- Если сохранился только `operation_id`, прочитайте [результат запроса](commands/execution.md#get_operation_status) в прежней области журнала. После `completed` проверьте содержимое `result`, включая `launchStatus`.
- Если известен `taskId`, продолжите [опрос задачи](commands/execution.md#get_project_export_status) по этому ID. Последнее выполнение проекта может принадлежать другому запросу.
- Если результат запуска остаётся неопределённым, сохраните исходные идентификаторы для сверки с администратором. Повторный запуск с новым UUID может продублировать работу.

## Остановить задачу

1. Проверьте [состояние](commands/execution.md#get_project_export_status) по GUID проекта и исходному `taskId`.
2. Подготовьте [план остановки](commands/execution.md#preview_project_export_cancellation) для этой пары. После согласования отправьте [запрос остановки](commands/execution.md#cancel_project_export) с новым UUID.
3. При `requested` продолжайте опрос исходной задачи. Зафиксируйте фактический конечный статус.

## Проверить приёмник

1. Узнайте `rowIdentifier` через [подробности проекта](commands/projects.md#verify_project).
2. Вызовите [проверку приёмника](commands/execution.md#inspect_project_receiver) с `checks: ["schema", "count"]`. Разберите расхождения и неопределённые типы.
3. Для просмотра примера данных добавьте `sample`, согласованные имена колонок в `sample_fields` и число строк в `sample_limit`. Учитывайте маскирование. Сравнивайте количество с источником с учётом отборов и сегментов.

## Настроить расписание

1. Прочитайте [действующее задание](commands/schedule.md#get_project_schedule) и уточните время по часам 1С.
2. Проверьте [план расписания](commands/schedule.md#preview_project_schedule). Для паузы передайте `enabled=false` без `schedule`. Перед включением согласуйте время, пользователя исполнения и возможный немедленный запуск.
3. [Примените план](commands/schedule.md#set_project_schedule) и повторно прочитайте задание. Сравните активность и расписание с согласованными значениями.

[Все команды по разделам](mcp-methods.md)
