# Настройка MCP 3.3.16

MCP читает `.env` из каталога `mcp/`. Сервер слушает `127.0.0.1:8001/mcp`; клиент передаёт `Authorization: Bearer <токен>` из `EXTRACTOR_PROJECTS_MCP_TOKENS`. Пароли и заголовки не печатай в команды, логи или навык.

## Маскирование и совместимость

В MCP 3.3.12 маскирование выборок приёмника включено по умолчанию для прямого
HTTP к 1С и DCC. Требуется доступный `receiver_inspection` (EPA_Projects 3.3.0+
в линейке 3.x). Ожидаемый контракт MCP 3.3.16 - EPA_Projects 3.3.6, минимальная
версия DCC - 2.0.2. Фактическую версию и возможности базы проверяйте через
`readiness`.

В `mcp/.env` переменная `EXTRACTOR_PROJECTS_MASK_PERSONAL_DATA` принимает
`true` (по умолчанию) или `false` (возвращать исходные значения).
Сервер заменяет значения известных полей с ПД и колонок без распознаваемого
исходного имени на строку `[СКРЫТО]`. Ответ перечисляет такие колонки в
`checks.sample.result.maskedFields`. Это действует при `details=True` и при
повторной выдаче выборки через `get_operation_status` в DCC.
Произвольный текст отдельно не анализируется.

## Прямой HTTP: несколько баз

```dotenv
EXTRACTOR_PROJECTS_TRANSPORT=direct_http
EXTRACTOR_PROJECTS_BASES_FILE=C:/secure/extractor-bases.yaml
EXTRACTOR_PROJECTS_DEFAULT_BASE_ID=erp
```

YAML имеет единственный корневой ключ `bases`, содержащий непустой список:

```yaml
bases:
  - base_id: erp
    name: ERP
    url: https://host/erp/hs/extractor-projects/v1
    user: service-user
    password: ""
    timeout: 60
    allow_http_dev: false
  - base_id: accounting
    name: Accounting
    url: https://host/accounting/hs/extractor-projects/v1
    user: service-user
    password: ""
```

Разрешённые поля базы: `base_id`, `name`, `url`, `user`, `password`, `allow_http_dev`, `ca_bundle`, `client_cert`, `client_key`, `timeout`. `base_id` уникален; сертификат клиента и ключ задаются вместе. Пустой пароль допустим, если так настроена публикация. YAML с реальными паролями хранится вне Git. Относительный путь к YAML считается от рабочего каталога процесса; для службы используйте абсолютный путь. `EXTRACTOR_PROJECTS_BASES_FILE` нельзя совмещать с `EXTRACTOR_PROJECTS_BASES`.

Для одной базы остаётся настройка `EXTRACTOR_PROJECTS_URL`, `EXTRACTOR_PROJECTS_USER`, `EXTRACTOR_PROJECTS_PASSWORD`. После подключения вызови `list_bases`, выбери `base_id`, передавай его в операции. База по умолчанию задаётся `EXTRACTOR_PROJECTS_DEFAULT_BASE_ID`.

## Через DCC v2

Поддерживается DCC начиная с **2.0.2**, Экстрактор 1С - начиная с **3.16.1.34**.

```dotenv
EXTRACTOR_PROJECTS_TRANSPORT=dcc
EXTRACTOR_PROJECTS_DCC_URL=https://dcc.example
EXTRACTOR_PROJECTS_DCC_USER=service-user
EXTRACTOR_PROJECTS_DCC_PASSWORD=<секрет из защищённого хранилища>
EXTRACTOR_PROJECTS_DCC_WAIT_TIMEOUT=60
EXTRACTOR_PROJECTS_DCC_POLL_INTERVAL=1
```

Список баз загружается из DCC, а не из YAML HTTP-публикаций. Включаются авторизованные коннекторы с `client_contract=extractor-1c/2.0` и командой `mcp` в `supported_commands`, в том числе временно offline. MCP работает с DCC; Экстрактор опрашивает DCC и возвращает результат задачи. Автоматического перехода на прямую публикацию 1С нет. Для работы необходимы серверные методы DCC, описанные в ТЗ интеграции; наличие адаптера MCP само по себе не подтверждает их развёртывание.

## Проверка транспорта и базы перед вызовом

1. Сверь указанную пользователем базу с настройками подключения по подтверждённым
   идентификаторам. Для `direct_http` сопоставь точный URL веб-публикации и её
   привязку к базе, для `dcc` - UUID коннектора и его регистрацию. Используй
   подтверждённые `Srvr` и `Ref`, когда они известны. Совпадения отображаемого
   имени недостаточно. Если привязку подтвердить нельзя, уточни её до вызова к базе.
2. Запрос проверки веб-публикации означает `direct_http`, явный запрос работы
   через DCC - `dcc`. Если подтверждены оба маршрута и выбор неясен, задай один
   вопрос, какой использовать, и дождись ответа. Сохраняй явный выбор пользователя
   для этой базы в текущем диалоге, пока условия не изменились.
3. До `readiness` и других вызовов к базе сверь `health().transport` и
   `configured`, затем `baseId` и `transport` в `list_bases()` выбранного MCP.
   `list_bases` показывает только активный маршрут экземпляра. Передавай явные
   `base_id` и `expected_transport` в каждый вызов к базе, включая чтение,
   preview, запись, выгрузку и статусы. `expected_transport` проверяет маршрут,
   заданный конфигурацией экземпляра. При несовпадении вызов отклоняется до
   обращения к базе или DCC.
4. Указывай транспорт рядом с каждым результатом проверки. Для проверки
   веб-публикации используй `readiness` в `direct_http`, который вызывает
   `/service/readiness` выбранной публикации. При недоступном маршруте сообщи
   запрошенный и настроенный транспорт. При ошибке сообщи маршрут и фактический
   результат, включая HTTP-статус, если он получен. Перед переходом на другой
   маршрут получи подтверждение пользователя. Для него нужен соответствующий
   экземпляр MCP и новый preview для последующей операции по плану.

Проверяй `readiness` выбранной базы и опубликованную версию методов 3.3.6. Развёртывание: [архитектура](references/deployment-architecture.md).
