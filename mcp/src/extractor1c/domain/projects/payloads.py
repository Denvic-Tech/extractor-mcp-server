"""Признаки полезной нагрузки проекта, от которых зависят требуемые возможности EPA."""
from copy import deepcopy
from typing import Any

from .definition import KAFKA_KEYS
from .iceberg import ICEBERG_FIELDS


def uses_iceberg_receiver(payload: dict[str, Any]) -> bool:
    """Настройки Iceberg в одиночном, заменяемом или многострочном определении."""
    if any(name in payload for name in ICEBERG_FIELDS):
        return True
    definition = payload.get("definition")
    if isinstance(definition, dict) and uses_iceberg_receiver(definition):
        return True
    return any(uses_iceberg_receiver(row) for row in payload.get("rows", []) if isinstance(row, dict))


_PROJECT_SETTING_FLAGS = ("includeGuids", "includeMetadataTypes")


def _source_definitions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if "rows" in payload:
        return payload["rows"]
    if "definition" in payload:
        return [payload["definition"]]
    return [payload] if "object" in payload or "queryText" in payload else []


def uses_s3_partitions(payload: dict[str, Any]) -> bool:
    rows = payload.get("rows", [payload.get("definition")])
    return "s3Partitions" in payload or (isinstance(rows, list) and any(
        isinstance(row, dict) and "s3Partitions" in row for row in rows
    ))


def missing_project_setting_flags(payload: dict[str, Any]) -> bool:
    return any(key not in row for row in _source_definitions(payload) for key in _PROJECT_SETTING_FLAGS)


def with_legacy_project_defaults(payload: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(payload)
    for row in _source_definitions(result):
        for key in _PROJECT_SETTING_FLAGS:
            row.setdefault(key, True)
    return result


def uses_query_source(payload: dict[str, Any]) -> bool:
    """Источник «Запрос» в одиночном, заменяемом или многострочном определении."""
    if "queryText" in payload:
        return True
    definition = payload.get("definition")
    if isinstance(definition, dict) and uses_query_source(definition):
        return True
    return any(uses_query_source(row) for row in payload.get("rows", []) if isinstance(row, dict))


def uses_column_names(payload: dict[str, Any]) -> bool:
    """Находит новые имена в одиночном, заменяемом и многострочном определении."""
    if payload.get("columnNames"):
        return True
    definition = payload.get("definition")
    if isinstance(definition, dict) and uses_column_names(definition):
        return True
    return any(uses_column_names(row) for row in payload.get("rows", []) if isinstance(row, dict))


def uses_project_creation_defaults(payload: dict[str, Any]) -> bool:
    """Проверка возможности для нового поля контракта, включая явное false."""
    return any("inheritExtractorSettings" in row for row in project_definition_rows(payload))


def project_definition_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Определения строк при одиночном, групповом и вложенном запросах."""
    nested = payload.get("definition")
    definition = nested if isinstance(nested, dict) else payload
    rows = definition.get("rows", [definition])
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def uses_dotted_field_addition(payload: dict[str, Any]) -> bool:
    """Отличить новое добавление по пути от правок уже сохранённых полей."""
    return any(
        change.get("add") is True and "." in change["source"]
        for change in payload.get("fieldChanges", [])
    )


def matches_field_mapping_row(payload: dict[str, object], response: dict[str, object]) -> bool:
    """Ответ 1С относится к той же сохранённой строке, что и запрос изменения полей."""
    if "rowIdentifier" in payload:
        return str(response.get("rowIdentifier")) == str(payload["rowIdentifier"])
    return response.get("currentTableName") == payload["currentTableName"]


def uses_kafka_schema(payload: dict[str, Any]) -> bool:
    return any(KAFKA_KEYS.intersection(row) for row in project_definition_rows(payload))
