# CSV в S3

[Все команды](../mcp-methods.md) · [Проекты и планы](projects.md) · [Запуск и статус](execution.md)

Формат метаданных и иерархия каталогов действуют на **все проекты подключения**.
Порядок уровней партиций задают в каждой строке проекта. Схему всего проекта
формирует Экстрактор 1С по маппингу включённых наборов.

Проверьте `oneCCapabilities` в ответе `readiness` для выбранной базы и маршрута.
Для новых операций требуется поддержка методов из таблицы в конце страницы.
Номер версии Экстрактора, в том числе 3.17, сам по себе её не подтверждает.
Для DCC необходима поддержка маршрутов и вложенных полей в самом DCC и в обработчике 1С.
Существующие запросы без новых параметров можно отправлять по-прежнему.

В примерах JSON приведены аргументы MCP. Для CLI сохраните соответствующий
блок в файл из параметра `--input`. Вместо `erp` укажите свою базу. Для DCC
замените `--route web` на `--route dcc` и проверьте идентификатор базы.

## get_s3_csv_connection

Выберите имя из `list_connections`. Команда возвращает формат данных,
настройки метаданных, иерархию и параметры CSV без ключей доступа.

```json
{"base_id":"erp","connection_name":"S3"}
```

```powershell
extractor1c get_s3_csv_connection --route web --base-id erp --connection-name S3 --json
```

## preview_s3_csv_connection

Передайте только изменяемые параметры. Чтобы отключить метаданные, передайте
`{"metadataEnabled":false}` в `settings`. Выбор `metadataFormat` сохраняется
независимо от включения. Возможные форматы - `YAML` и `JSON`.
Иерархия `segments` использует сегменты, `flat` задаёт плоский список,
`partitions` использует уровни из строк проекта.

```json
{
  "base_id": "erp",
  "change": {
    "connectionName": "S3",
    "settings": {"metadataEnabled": true, "metadataFormat": "JSON", "hierarchy": "partitions"}
  }
}
```

```powershell
extractor1c preview_s3_csv_connection --route web --input connection.json --json
```

Сверьте `summary.requested`, затронутые проекты и предупреждения. Для записи
нужны согласованные изменения, `approved: true` и полученный `planId`.

## set_s3_csv_connection

**Запись.** Подставьте идентификатор плана и новый UUID операции.

```json
{"base_id":"erp","plan_id":"PLAN_ID","operation_id":"704a4438-6610-40aa-858e-d63a11b38560"}
```

```powershell
extractor1c set_s3_csv_connection --route web --base-id erp --plan-id PLAN_ID --operation-id 704a4438-6610-40aa-858e-d63a11b38560 --json
```

Повторно прочитайте подключение. Если 1С отклонила запись из-за изменения
состояния, заново проверьте параметры и подготовьте новый план. При потере
ответа запросите `get_operation_status` с исходным UUID. До выяснения
результата не повторяйте запись с новым UUID.

## preview_s3_csv

Чтобы получить схему сохранённого проекта, укажите его имя. Для проверки
черновика передайте в `request.project` определение из `preview_project`,
включая строки, маппинг или изменение с `expectedState`. Проверка не сохраняет
проект, не запускает выгрузку и не создаёт объекты S3.

```json
{"base_id":"erp","request":{"project":{"projectName":"orders"},"includeMetadata":true}}
```

```powershell
extractor1c preview_s3_csv --route web --input preview.json --json
```

Проверьте `valid`, диагностику и примеры путей в `datasets`. При
`includeMetadata: true` (по умолчанию) успешный ответ содержит один объект
`metadata` с полями `fileName`, `content` и `sha256`. Сохраните строку
`content` в UTF-8 без добавления BOM или перевода строки. MCP сверяет SHA-256
до передачи файла клиенту. При отключённых метаданных для проверки путей
передайте `includeMetadata: false`.

## Партиции строки проекта

В `preview_project` укажите `s3Partitions` рядом с `tableName` при создании
строки. Для изменения только уровней получите `stateToken` из
`verify_project_summary` и подставьте его в `expectedState`.

```json
{
  "base_id": "erp",
  "definition": {
    "projectName": "orders",
    "currentTableName": "orders",
    "expectedState": "STATE_TOKEN",
    "s3Partitions": [
      {"name":"month","source":"field","field":"Дата","transform":"month"},
      {"name":"region","source":"field","field":"Адрес.Город","transform":"prefix","length":2},
      {"name":"customer","source":"field","field":"Контрагент","transform":"bucket","buckets":16},
      {"name":"started","source":"exportTime","transform":"hour"},
      {"name":"task","source":"taskId","transform":"identity"}
    ]
  }
}
```

```powershell
extractor1c preview_project --route web --input levels.json --json
```

- Первый уровень задаёт внешний каталог. Имена из латинских букв, цифр и `_`
  не начинаются с цифры и уникальны без учёта регистра.
- Для даты и времени старта доступны `year`, `month`, `week`, `day`, `hour`.
  Для строки `length` - положительное целое, для ссылки `buckets` - от 2 до 65536.
  Тип поля и применимость правила проверяет 1С.
- `exportTime` и `taskId` не требуют поля в CSV. Сегментацию очереди задают
  отдельно. Параметры прямого приёмника Iceberg здесь неприменимы.
- Пропуск `s3Partitions` сохраняет уровни. Явный `[]` очищает неактивные правила.
  В режиме `partitions` 1С обязана отклонить пустой список.

Примените согласованный план через `create_project` или `update_project`
с `plan_id` и новым `operation_id`. Проверьте `verification` и порядок
`rows[].s3Partitions`. Для типов всех полей используйте `verify_project`
с `details: true`. Сохранение проекта не меняет общее подключение.

## Требования к API Экстрактора

| Метод EPA | Возможность в `service/readiness` | Ожидаемые данные |
| --- | --- | --- |
| `connections/s3/get` | `s3_csv_connection_read` | По `connectionName` вернуть имя, `dataFormat: CSV`, `metadataEnabled`, `metadataFormat`, `hierarchy` и `csv` |
| `connections/s3/preview` | `s3_csv_connection_preview` | Принять содержимое `change`. Вернуть `connectionName`, `approved`, `requested` с точными значениями `settings`, `affectedProjects`, `warnings`, `blockers` и для одобренного плана `expectedConnectionState` |
| `connections/s3/set` | `s3_csv_connection_write` | Принять содержимое `change` и `expectedConnectionState`. Проверить состояние до записи. Вернуть `ok: true`, `connectionName` и применённые параметры в `applied`. При конфликте вернуть HTTP 409, `code: S3_CONNECTION_STATE_CHANGED`, `writeApplied: false` |
| `projects/s3/preview` | `s3_csv_preview`, для файла также `s3_csv_metadata` | Принять содержимое `request`. Вернуть `projectName`, `valid`, `datasets`, `errors`, `warnings` и запрошенный файл `metadata` |
| `projects/preview` | `s3_csv_partitions_preview` | Вернуть `approved`, `projectName`, для каждой строки `table` и `s3Partitions`. Для изменения уровней вернуть `currentTableName`, `projectRef`, `stateMatches`, `conflict` и `s3Partitions` |
| `projects/create`, `projects/update` | `s3_csv_partitions_write` | Учитывать уровни в проверке состояния. Возвращать их при чтении `projects/verify` и в снимке состояния |
| `projects/export/preview`, `projects/export/start` | `s3_csv_export` для расширенного режима | В предпросмотре обозначить расширенный режим `s3Csv: true`. При запуске использовать сохранённые настройки |

## Статус публикации

Для запуска используйте `preview_project_export` и `start_project_export` по плану.
Проверяйте `get_project_export_status` по исходному `taskId`. Для получения
сведений о публикации требуется возможность `s3_csv_status`.

```json
{"base_id":"erp","project_guid":"2f48775a-60bf-4f4f-b49f-a6e50d96e52b","task_id":"929be47e-8963-4f91-b11e-09c5e1f4dd22","include_s3_csv":true}
```

```powershell
extractor1c get_project_export_status --route web --input status.json --json
```

При `include_s3_csv: true` MCP передаёт `includeS3Csv: true` в `projects/export/status`.
В объекте `s3Csv` проверьте время начала `startedAt`, при включённых метаданных
ключ `metadataKey` и результат `metadataStatus` (`written` или `reused`).
Список `manifests` содержит имена наборов `table` и ключи манифестов `key`.
Без этих сведений обычный статус задачи не подтверждает публикацию схемы.
