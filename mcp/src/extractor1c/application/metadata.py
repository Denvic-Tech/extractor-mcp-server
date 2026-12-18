"""Чтение метаданных 1С: поиск объектов, поля объекта, граф ссылок.

База с транспортом DCC читает неизменяемый снимок метаданных; прямая база —
живые методы EPA. Автоматического перехода между маршрутами нет.
"""
import re
from typing import Any, Literal

from ..domain.decisions import graph_choices
from ..domain.identifiers import FIELD_PATH
from ..domain.metadata.requests import DescribeObjectRequest
from ..domain.paging import bounded_page, list_payload, page
from .capabilities import require_capabilities
from .errors import ApplicationError
from .ports import AppContext, CallApi
from .reference_graph import analyze_reference_graph

GraphView = Literal["summary", "choices", "edges", "tree"]


def search_metadata(call_api: CallApi, query: str = "", kinds: list[str] | None = None,
                    cursor: int = 0, limit: int = 50) -> dict[str, Any]:
    if len(query) > 200:
        raise ValueError("query is too long")
    allowed_kinds = set(kinds or [])
    if len(allowed_kinds) > 20 or any(
        not isinstance(kind, str) or not re.fullmatch(r"[A-Za-zА-Яа-яЁё]+", kind)
        for kind in allowed_kinds
    ):
        raise ValueError("invalid metadata kinds")
    values = list_payload(call_api("metadata/list", {}), "objects", "items")
    names = sorted(str(value) for value in values)
    folded = query.casefold().strip()
    filtered = [
        name for name in names
        if (not folded or folded in name.casefold())
        and (not allowed_kinds or name.partition(".")[0] in allowed_kinds)
    ]
    return page(filtered, cursor, limit)


def describe_object_page(call_api: CallApi, object_name: str, name_filter: str = "",
                         reference_only: bool = False, cursor: int = 0,
                         limit: int = 100) -> dict[str, Any]:
    """Отобрать поля прямого ответа EPA и вернуть страницу после фильтрации.

    Поле name служит для отбора и обращения к 1С. Синоним передаём для
    отображения, только если он есть в исходных метаданных.
    """
    if len(name_filter) > 200:
        raise ValueError("nameFilter is too long")
    fields = list_payload(call_api("metadata/describe", {"object": object_name}), "fields", "items")
    folded = name_filter.casefold().strip()
    filtered = []
    for raw in fields:
        if not isinstance(raw, dict):
            continue
        field = {
            key: raw.get(key) for key in ("name", "synonym", "type", "types", "kind", "metadataTargets", "use")
            if key in raw
        }
        if folded and folded not in str(field.get("name", "")).casefold():
            continue
        targets = field.get("metadataTargets")
        if reference_only and not targets:
            continue
        filtered.append(field)
    result = page(filtered, cursor, limit)
    result["object"] = object_name
    source_fields = [field for field in fields if isinstance(field, dict)]
    # Прямой API возвращает массив полей. Правило табличной части относится
    # ко всей странице, даже если фильтр исключил все строки.
    section_uses = {field["tabularSectionUse"] for field in source_fields
                    if field.get("tabularSectionUse") in ("ForItem", "ForFolder", "ForFolderAndItem")}
    # Если источник прислал разные правила для одной части, выбирать одно из них нельзя.
    if len(section_uses) == 1:
        result["use"] = section_uses.pop()
    result["metadataEnriched"] = (
        all("metadataTargets" in field for field in source_fields) if source_fields else True
    )
    return result


def search(ctx: AppContext, query: str, kinds: list[str] | None, cursor: int, limit: int,
           snapshot_id: str | None) -> Any:
    """Имена объектов метаданных постранично, без выдачи полного каталога."""
    try:
        if ctx.transport == "dcc":
            result = ctx.read_snapshot("objects", snapshot_id, params={
                "query": query, "kinds": kinds or [], "cursor": cursor, "limit": limit})
            descriptions = result["items"]
            if any(not isinstance(item, dict) or not isinstance(item.get("fullName"), str)
                   for item in descriptions):
                raise ApplicationError("Invalid DCC metadata object names")
            return {**result, "items": [item["fullName"] for item in descriptions],
                    "objectDescriptions": descriptions}
        if snapshot_id is not None:
            raise ValueError("snapshot_id requires DCC transport")
        return search_metadata(ctx.call, query, kinds, cursor, limit)
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None


def describe_fields(ctx: AppContext, object_name: str, name_filter: str, reference_only: bool,
                    cursor: int, limit: int, snapshot_id: str | None) -> Any:
    """Компактная страница полей объекта с точными целями ссылок."""
    try:
        if ctx.transport == "dcc":
            # DCC уже разделяет use реквизита и правило самой табличной части.
            return ctx.read_snapshot("fields", snapshot_id, params={
                "object": object_name, "name_filter": name_filter, "reference_only": reference_only,
                "cursor": cursor, "limit": limit})
        if snapshot_id is not None:
            raise ValueError("snapshot_id requires DCC transport")
        return describe_object_page(ctx.call, object_name, name_filter, reference_only, cursor, limit)
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None


def count_source_rows(ctx: AppContext, object_name: str) -> dict[str, Any]:
    """Count readable source rows via live EPA on the selected route."""
    request = DescribeObjectRequest(object=object_name, countOnly=True)
    require_capabilities(ctx.call, "metadata_source_count")
    result = ctx.call("metadata/describe", request.model_dump())
    count = result.get("sourceCount") if isinstance(result, dict) else None
    if (not isinstance(count, dict) or result.get("object") != object_name
            or count.get("exact") is not True or count.get("scope") != "readable_source_rows"
            or not isinstance(count.get("value"), str) or re.fullmatch(r"0|[1-9][0-9]*", count["value"]) is None):
        raise ApplicationError("EPA did not return an exact row count for the selected 1C source")
    return {"object": object_name, "sourceCount": {
        "value": count["value"], "exact": True, "scope": "readable_source_rows",
    }}


def reference_graph(ctx: AppContext, object_name: str, expand_paths: list[str] | None, max_depth: int,
                    max_nodes: int, max_edges: int, include_tabular_sections: bool,
                    account_scope: dict | None, snapshot_id: str | None, *, focus_path: str | None = None) -> Any:
    """Исходящие ссылки объекта. Область счетов читается только живыми методами EPA."""
    try:
        if ctx.transport == "dcc" and account_scope is None:
            return ctx.read_snapshot("reference-graph", snapshot_id, body={
                "object": object_name, "expand_paths": [focus_path] if focus_path else expand_paths or [],
                "max_depth": max_depth,
                "max_nodes": max_nodes, "max_edges": max_edges,
                "include_tabular_sections": include_tabular_sections})
        if snapshot_id is not None:
            raise ValueError("snapshot_id requires DCC snapshot graph without live account_scope")
        return analyze_reference_graph(
            ctx.call, object_name, expand_paths, max_depth, max_nodes, max_edges,
            include_tabular_sections, account_scope, focus_path=focus_path,
        )
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None


def _matches_path(candidate: str, path: str) -> bool:
    return candidate == path or path.startswith(candidate + ".") or candidate.rpartition(".")[0] == path


def _tree_branch(nodes: list[dict], path: str) -> list[dict]:
    return [
        {**node, "children": _tree_branch(node.get("children", []), path)}
        for node in nodes if _matches_path(node.get("path") or "", path)
    ]


def reference_graph_page(
    ctx: AppContext, object_name: str, expand_paths: list[str] | None, max_depth: int,
    max_nodes: int, max_edges: int, include_tabular_sections: bool,
    account_scope: dict | None, snapshot_id: str | None, *, view: GraphView,
    path: str | None, cursor: int, limit: int, max_response_chars: int,
) -> dict[str, Any]:
    """Return one bounded representation and preserve the backend completeness flags."""
    try:
        page([], cursor, limit)
        if max_response_chars < 1:
            raise ValueError("max_response_chars must be positive")
        if path is not None and (len(path) > 512 or not re.fullmatch(FIELD_PATH, path) or expand_paths):
            raise ValueError("Use one valid relative path without expand_paths")
        if account_scope is not None and (view != "tree" or path is not None):
            raise ValueError("account_scope requires view='tree' without path")
        if view == "summary":
            if path is not None or expand_paths:
                raise ValueError("Use view='choices', 'edges' or 'tree' to expand paths")
            source = describe_fields(ctx, object_name, "", False, cursor, limit, snapshot_id)
            items = [
                {key: field[key] for key in ("name", "type", "types", "kind", "use") if key in field}
                | {"referenceCount": len(field["metadataTargets"])
                   if isinstance(field.get("metadataTargets"), list) else None}
                for field in source["items"]
            ]
            total = source["total"]
        else:
            source = reference_graph(
                ctx, object_name, expand_paths, max_depth, max_nodes, max_edges,
                include_tabular_sections, account_scope, snapshot_id, focus_path=path,
            )
            if view == "tree":
                branches = source["tree"]["children"]
                values = _tree_branch(branches, path) if path is not None else branches
            else:
                key = "choices" if view == "choices" else "edges"
                values = graph_choices(source)[key] if view == "choices" else source[key]
                if path is not None:
                    values = [item for item in values if _matches_path(item.get("path") or "", path)]
            window = page(values, cursor, limit)
            items, total = window["items"], window["total"]
        warnings = list_payload(source, "warnings") + list_payload(source, "objectWarnings")
        enriched = source.get("metadataEnriched")
        context = {
            "object": object_name, "view": view,
            "sourceComplete": source.get("complete", enriched is True and not warnings),
            "sourceTruncated": source.get("truncated", False),
            "warningCount": len(warnings),
        }
        for key in ("snapshotId", "metadataEnriched", "virtualTable", "use", "tabularSectionUses"):
            if key in source:
                context[key] = source[key]
        return bounded_page(items, cursor, total, context, max_response_chars)
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None
