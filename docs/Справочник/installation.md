# Установка и настройка MCP и CLI

Один локальный пакет версии **3.3.16** устанавливает две команды.
Выберите способ работы, затем настройте доступ к базе.
Команды ниже выполняются из каталога `mcp/`.

| Режим | Что установить | Как запускать |
| --- | --- | --- |
| [MCP через stdio](client-connection.md#stdio) | Python 3.11+ и ИИ-клиент с поддержкой MCP | Клиент запускает `extractor1c-mcp --transport stdio` |
| [MCP через HTTP](client-connection.md#streamable-http) | Python 3.11+ или Docker с Compose v2 | Запустите `extractor1c-mcp` или контейнер, подключите клиент к `/mcp` |
| [CLI](cli.md) | Python 3.11+ с `pip` и `venv` | Вызывайте `extractor1c ИМЯ` для каждой операции |

## Что потребуется

- Экстрактор 1С в BI **3.16.1.34 или новее** с лицензией.
- Методы Экстрактора с контрактом **EPA_Projects 3.3.6**.
- Доступ с машины, где работает MCP или CLI, к web-публикации 1С или DCC **2.0.2+**.

Установщик MCP не устанавливает и не обновляет Экстрактор в базе 1С.
Подготовку Экстрактора выполняют по
[документации продукта](https://docs.denvic.tech/extractor_docs/extractor_docs/).

Одну и ту же базу можно использовать через её web-публикацию и через DCC.
При прямом доступе нужен адрес API вида
`https://1c.example.test/erp/hs/extractor-projects/v1`, а не адрес web-клиента.
При работе через DCC база получает команды исходящим обменом; её web-публикация
для этого не нужна. Для поиска полей через DCC нужен актуальный снимок метаданных.

## Первичная установка

Получите репозиторий:

```text
git clone https://github.com/Denvic-Tech/extractor-mcp-server.git
cd extractor-mcp-server/mcp
```

На Windows запустите установщик:

```powershell
py -3 scripts/install.py
```

На Linux/macOS:

```bash
python3 scripts/install.py
```

Установщик предложит локальный Python или Docker, запросит адрес и учётные
данные подключения и создаст `.env` и `bases.yaml`.
Для CLI и локального MCP ответьте «нет» на вопрос о Docker и выберите создание `.venv` с установкой зависимостей.
Для Docker - собрать и запустить контейнер.

Существующие файлы настроек установщик не заменяет.
Чтобы создать только настройки, используйте `--configure-only`.
Для намеренной замены есть `--overwrite`: исходные файлы сохраняются
в `.local-backups/installer-...` в корне репозитория.
При настройке уже работающего сервера обычно достаточно изменить его файлы,
а не запускать установщик повторно.

Пароли вводятся скрыто. Установщик создаёт случайный токен MCP и записывает
его в `.env`, не выводя на экран. Созданный им `bases.yaml` использует
JSON-нотацию; это допустимый YAML.

## Настройка установленного сервера

CLI использует те же файлы настроек. При отдельной установке передайте путь к `.env` через `--env-file`.

Основные файлы расположены в каталоге `mcp/`:

| Путь | Назначение |
| --- | --- |
| `.env` | Параметры MCP, доступ ИИ-клиентов и подключение к DCC, если он используется. |
| `bases.yaml` | Имена, адреса и учётные данные баз для прямого доступа к публикациям 1С. |
| `skills/.user-skills/` | Ваши дополнительные навыки для ИИ-помощника. |
| `state/` | Журнал операций, планы и сохраняемые сценарии при стандартном локальном запуске. |

Примеры:
[.env.example](../../mcp/.env.example)
и [bases.example.yaml](../../mcp/bases.example.yaml).

Переменные окружения процесса имеют приоритет над `.env`.
CLI перечитывает настройки при каждом запуске. Для MCP перезапустите локальный сервер после изменения конфигурации.
В Docker примените изменения с пересозданием контейнера:

```text
docker compose -f docker-compose.install.yml up -d --force-recreate
```

Файлы настроек содержат учётные данные. Ограничьте к ним доступ и не добавляйте
их в Git. На Linux/macOS можно установить права `chmod 600 .env bases.yaml`;
на Windows настройте NTFS-права для владельца и учётной записи службы.

### Файл .env

Для прямого доступа к базам:

```dotenv
EXTRACTOR_PROJECTS_TRANSPORT=direct_http
EXTRACTOR_PROJECTS_BASES_FILE=bases.yaml
EXTRACTOR_PROJECTS_DEFAULT_BASE_ID=erp
EXTRACTOR_PROJECTS_MCP_TOKENS=REPLACE_WITH_RANDOM_MCP_TOKEN
EXTRACTOR_PROJECTS_OPERATION_DB=state/operations.sqlite3
```

- `BASES_FILE` указывает на список баз. При относительном пути запускайте
  MCP из `mcp/`. CLI отсчитывает путь от каталога файла настроек.
- `DEFAULT_BASE_ID` задаёт базу по умолчанию. При нескольких базах без неё
  клиент должен явно передавать `base_id`.
- `MCP_TOKENS` содержит токен доступа ИИ-клиента к MCP по HTTP. Это отдельный
  токен, а не пароль базы или DCC. При пустом значении HTTP-вызовы, кроме
  `/health`, не разрешаются. Для `stdio` и CLI он не нужен.
- `OPERATION_DB` задаёт файл журнала. Относительный путь разрешается от каталога
  установки `mcp/`, независимо от рабочего каталога процесса.

При использовании MCP по HTTP замените заглушку токена случайным секретом.
Для получения токена используйте Python в своём закрытом терминале:

```text
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Для подключения к DCC:

```dotenv
EXTRACTOR_PROJECTS_TRANSPORT=dcc
EXTRACTOR_PROJECTS_DCC_URL=https://dcc.example.test
EXTRACTOR_PROJECTS_DCC_USER=REPLACE_WITH_DCC_USER
EXTRACTOR_PROJECTS_DCC_PASSWORD='REPLACE_WITH_DCC_PASSWORD'
EXTRACTOR_PROJECTS_MCP_TOKENS=REPLACE_WITH_RANDOM_MCP_TOKEN
EXTRACTOR_PROJECTS_DCC_WAIT_TIMEOUT=60
EXTRACTOR_PROJECTS_OPERATION_DB=state/operations.sqlite3
```

Укажите корень DCC или адрес с окончанием `/api`; не используйте `/docs`
или `/v2`. Пароль DCC должен быть непустым.
Список доступных баз в этом случае поступает из DCC, а не из `bases.yaml`.
Параметр `TRANSPORT` относится к настройке экземпляра MCP, а не закрепляет
единственный способ доступа за самой базой.

Необязательные параметры:

| Параметр с префиксом `EXTRACTOR_PROJECTS_` | Назначение |
| --- | --- |
| `TIMEOUT` | Тайм-аут одного исходящего запроса, по умолчанию 60 секунд. |
| `DCC_WAIT_TIMEOUT` | Срок ожидания результата задачи DCC, по умолчанию 60 секунд. |
| `DCC_POLL_INTERVAL` | Пауза между опросами результата DCC, по умолчанию 1 секунда. |
| `PLAN_TTL_SECONDS` | Срок действия плана, по умолчанию 900 секунд. |
| `CA_BUNDLE` | PEM-файл доверенных сертификатов для исходящих HTTPS-запросов. |
| `CLIENT_CERT`, `CLIENT_KEY` | Пара файлов для mTLS, задаются вместе. |

В `.env` используйте однострочные значения. Значения с переносами строк
или `${...}` установщик не записывает; передавайте их через окружение процесса
или используемый менеджер секретов.

### Файл bases.yaml

Для каждой прямой публикации добавьте запись:

```yaml
bases:
  - base_id: erp
    name: ERP
    url: https://1c.example.test/erp/hs/extractor-projects/v1
    user: REPLACE_WITH_1C_USER
    password: 'REPLACE_WITH_1C_PASSWORD'
  - base_id: accounting
    name: Бухгалтерия
    url: https://1c.example.test/accounting/hs/extractor-projects/v1
    user: REPLACE_WITH_1C_USER
    password: 'REPLACE_WITH_1C_PASSWORD'
```

`base_id` должен быть уникальным, а `url` - полным адресом API.
Пустой пароль 1С записывается как `password: ''`, а не YAML `null`.
При необходимости у базы можно указать `timeout`, `allow_http_dev`,
`ca_bundle` и пару `client_cert`/`client_key`.

Для эксплуатации используйте HTTPS. `allow_http_dev: true` предназначен
для доверенного тестового окружения и ослабляет проверку TLS.
В Docker пути сертификатов должны существовать внутри контейнера;
при необходимости добавьте подключение файлов только для чтения.

### Пользовательские навыки

Добавляйте собственные инструкции в:

```text
mcp/skills/.user-skills/<имя-навыка>/SKILL.md
```

Например:

```text
mcp/skills/.user-skills/
  company-rules/
    SKILL.md
    references/
      export-rules.md
```

Файлы должны быть в UTF-8. Пример `SKILL.md`:

```markdown
---
name: company-rules
description: Правила подготовки выгрузок в компании.
---

# Правила подготовки выгрузок

Применяй эти правила при настройке проектов выгрузки.
Подробности находятся в references/export-rules.md.
```

MCP показывает навык через `list_skills` с ID
`.user-skills/company-rules`. Содержимое читается через `get_skill`.
Изменения файлов доступны без перезапуска сервера.

В поставляемом Compose-файле каталог с хоста уже подключён к
`/app/mcp/skills/.user-skills` только для чтения.
Редактируйте файлы на хосте и сохраняйте каталог при обновлении.
[Подробности о навыках и настройке своего Compose](user-skills.md).

## Запуск

### Локальный Python

Если установщик уже создал окружение и поставил пакет, сразу перейдите
к своему режиму. Для ручной установки на Windows выполните команды ниже.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

На Linux или macOS выполните следующие команды.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

### CLI

На Windows в PowerShell вызовите консоль из окружения установки.

```powershell
.\.venv\Scripts\extractor1c.exe --help
.\.venv\Scripts\extractor1c.exe list_bases --json
.\.venv\Scripts\extractor1c.exe readiness --base-id erp --json
```

На Linux или macOS выполните те же запросы.

```bash
.venv/bin/extractor1c --help
.venv/bin/extractor1c list_bases --json
.venv/bin/extractor1c readiness --base-id erp --json
```

В последней команде замените `erp` на полученный `baseId`. Если нужны оба
маршрута, укажите настройки прямых баз и DCC в одном файле, а в командах
последовательно используйте `--route web` или `--route dcc` с идентификатором
из соответствующего списка. [Передача JSON и примеры CLI](cli.md).

### MCP через Python

Для stdio укажите в ИИ-клиенте путь к `extractor1c-mcp` и аргументы
`--transport stdio`. Процессом управляет клиент.

Для Streamable HTTP на Windows запустите `.\.venv\Scripts\extractor1c-mcp.exe`,
на Linux или macOS - `.venv/bin/extractor1c-mcp`.
Адрес по умолчанию `http://127.0.0.1:8001/mcp`. Другой адрес и порт
задаются параметрами `--host` и `--port`.
[Как подключить ИИ-клиент](client-connection.md).

### Docker

Подготовьте `.env` и `bases.yaml`, затем выполните:

```text
docker compose -f docker-compose.install.yml config --quiet
docker compose -f docker-compose.install.yml up -d --build
docker compose -f docker-compose.install.yml ps
```

При работе только через DCC файл для подключения в контейнер всё равно нужен;
если списка прямых баз нет, создайте `bases.yaml` с содержимым `bases: []`.
Не заменяйте им существующий рабочий список баз.

Compose публикует сервер на `127.0.0.1:8001`, сохраняет журнал в постоянном
volume и монтирует настройки баз и пользовательские навыки только для чтения.
На Windows/macOS Docker должен работать с Linux-контейнерами.
Python на хосте для ручного запуска Compose не требуется.

Для удалённого ИИ-клиента настройте HTTPS-прокси и передачу заголовка
`Authorization: Bearer <токен MCP>`. Если используется собственное доменное имя,
задайте `EXTRACTOR_PROJECTS_ALLOWED_HOSTS` в окружении серверного процесса;
в Docker его можно передать через `env_file`.
[Подробнее о подключении клиента](client-connection.md).

## Проверка после запуска

1. Для MCP по HTTP проверьте `/health`, затем подключите ИИ-клиент. Для stdio дождитесь подключения клиента. В CLI выполните `extractor1c health`.
2. При работе с агентом прочитайте [навыки](user-skills.md).
3. Вызовите `list_bases` и передайте полученный `baseId` в `readiness` как `base_id`. Проверьте журнал, версию EPA и возможности выбранной базы.
4. Прочитайте список проектов или поля знакомого объекта. [Примеры для обоих режимов](use-cases.md#проверить-установку).

Если DCC не успел вернуть результат изменяющей операции, сохраняйте её
`operation_id` и проверяйте `get_operation_status` для той же базы.
Не заменяйте неопределённую операцию новым запуском.
Успешную выгрузку подтверждает статус `succeeded` исходной задачи.

## Обновление и автозапуск

Перед обновлением дождитесь завершения команд CLI, остановите запущенный сервер MCP и сохраните `.env`, `bases.yaml`,
`skills/.user-skills/` и журнал состояния.
При нестандартном `OPERATION_DB` сохраните указанный каталог.
В Docker сохраните постоянный volume целиком.

Получите новую версию репозитория.
Для локального Python повторите установку пакета
командой `python -m pip install -e .` в активированном окружении. Для CLI проверьте `extractor1c --version`. Для MCP запустите сервер или переподключите клиент stdio.
Для Docker выполните `docker compose -f docker-compose.install.yml up -d --build`.
Не используйте `down -v` при обычном обновлении: эта команда удаляет volume
с сохранённым состоянием.

Для постоянного HTTP-запуска настройте службу ОС с абсолютным путём
к интерпретатору, рабочим каталогом `mcp/`, доступом к настройкам и правом
записи в журнал. Для `stdio` процесс обычно запускает сам ИИ-клиент.

[Устранение проблем](troubleshooting.md)
· [Настройка клиента](client-connection.md)
