# Шаблоны проектов

[Все команды](../mcp-methods.md) · [Сценарии применения](../use-cases.md)

- [Получить схему шаблона](#get_project_template_schema)
- [Проверить шаблон локально](#validate_project_template)
- [Проверить шаблон в выбранной базе](#preview_project_template)

В блоке MCP показаны аргументы инструмента с именем из заголовка. Для CLI используйте команду в активированном окружении. Замените примеры имён и идентификаторов значениями из своей установки.

## get_project_template_schema

**Получить схему шаблона.** Возвращает JSON Schema для значения параметра `request`. Можно вызвать до выбора базы.

Аргументы не требуются.

**MCP**

```json
{}
```

**CLI**

```powershell
extractor1c get_project_template_schema --json
```

Используйте `schemaVersion` и `definition` из схемы. Схема всей команды доступна в CLI через `validate_project_template --schema`. Для проверки правил вызовите `validate_project_template`.

## validate_project_template

**Проверить шаблон локально.** Разбирает версию, структуру и правила сегментации без подключения к 1С. Файл CLI должен содержать внешний ключ `request`.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `request` | `--request` | объект | обязательно | Объект с целым `schemaVersion=1` и `definition`. Для шаблона укажите массив `segmentation`. |

Для MCP передайте этот объект аргументов. Для CLI сохраните его в `validate_project_template.json` в UTF-8.

```json
{
  "request": {
    "schemaVersion": 1,
    "definition": {
      "projectName": "Курсы",
      "object": "Справочник.Валюты",
      "tableName": "currencies",
      "segmentation": []
    }
  }
}
```

**CLI**

```powershell
extractor1c validate_project_template --input validate_project_template.json --json
```

Ожидайте `valid=true`, `validationLevel=request`, `metadataChecked=false` и `planId=null`. Для проверки источника и приёмника передайте тот же `request` в `preview_project_template`.

## preview_project_template

**Проверить шаблон в выбранной базе.** Преобразует шаблон в штатное определение проекта и готовит план создания через web или DCC.

| MCP и JSON | CLI | Тип | Требование или значение по умолчанию | Назначение |
| --- | --- | --- | --- | --- |
| `request` | `--request` | объект | обязательно | Объект с целым `schemaVersion=1` и `definition`. Для шаблона укажите массив `segmentation`. |
| `metadata_snapshot_id` | `--metadata-snapshot-id` | строка | по ситуации | Идентификатор снимка DCC для проверки метаданных проекта. |
| `base_id` | `--base-id` | строка | по ситуации | Значение `baseId` из `list_bases`. Укажите явно, если доступно несколько баз и нет базы по умолчанию. |

Для MCP передайте этот объект аргументов. Для CLI сохраните его в `preview_project_template.json` в UTF-8.

```json
{
  "base_id": "erp",
  "request": {
    "schemaVersion": 1,
    "definition": {
      "projectName": "Курсы",
      "object": "Справочник.Валюты",
      "tableName": "currencies",
      "segmentation": []
    }
  }
}
```

**CLI**

```powershell
extractor1c preview_project_template --input preview_project_template.json --json
```

Проверьте решение и доступность подключения. Если план одобрен, передайте его `planId` в `create_project`. [Формат шаблона](../project-template-contract.md).
