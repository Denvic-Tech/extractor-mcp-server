"""Поиск источников, чтение полей и обход ссылок.

При работе через DCC страницы поиска и полей относятся к снимку snapshot_id.
Подсчёт строк описывает доступные данные в 1С и требует живого вызова.
"""
from typing import Any

from ....application import metadata
from ....application.errors import ApplicationError
from ....application.metadata import GraphView
from ....domain.decisions import field_choices, graph_choices
from ..context import CONTEXT
from ..registry import READ, base_tool, threaded_tool


@threaded_tool(annotations=READ)
@base_tool
def list_metadata() -> Any:
    """Read all 1C metadata objects. Prefer search_metadata for hosted clients."""
    return CONTEXT.call("metadata/list", {})


@threaded_tool(annotations=READ)
@base_tool
def get_metadata_snapshot(snapshot_id: str | None = None) -> dict[str, Any]:
    """Read DCC snapshot provenance; reuse snapshotId for paging and project plans."""
    return CONTEXT.read_snapshot("snapshot", snapshot_id)


@threaded_tool(annotations=READ)
@base_tool
def search_metadata(query: str = "", kinds: list[str] | None = None,
                    cursor: int = 0, limit: int = 50,
                    snapshot_id: str | None = None) -> Any:
    """Search and page metadata names without returning the complete metadata catalog."""
    return metadata.search(CONTEXT, query, kinds, cursor, limit, snapshot_id)


@threaded_tool(annotations=READ)
@base_tool
def describe_object(object: str, count_only: bool = False) -> Any:
    """Read object fields, or count readable rows of its physical 1C table when count_only is true."""
    if count_only:
        return metadata.count_source_rows(CONTEXT, object)
    return CONTEXT.call("metadata/describe", {"object": object})


@threaded_tool(annotations=READ)
@base_tool
def describe_object_fields(object: str, name_filter: str = "",
                           reference_only: bool = False, cursor: int = 0,
                           limit: int = 100, snapshot_id: str | None = None, details: bool = False) -> Any:
    """Read a compact, filtered page of object fields and exact metadata targets."""
    result = metadata.describe_fields(CONTEXT, object, name_filter, reference_only, cursor, limit, snapshot_id)
    return result if details else field_choices(result, object)


@threaded_tool(annotations=READ)
@base_tool
def analyze_reference_graph(object: str, expand_paths: list[str] | None = None,
                            max_depth: int = 4, max_nodes: int = 500,
                            max_edges: int = 2000,
                            include_tabular_sections: bool = True,
                            account_scope: dict | None = None,
                            snapshot_id: str | None = None, details: bool = False, *,
                            view: GraphView | None = None, path: str | None = None,
                            cursor: int = 0, limit: int = 50, max_response_chars: int | None = None) -> Any:
    """Find outgoing references and dotted snowflake paths for any 1C entity.

    Expand selected paths and nonperiodic information registers. Skip periodic
    registers. Discover document tabular sections with the updated 1C API.
    Use view='summary' for fields and counts, or choose 'choices', 'edges' or 'tree'.
    Explicit views are paged and bounded by max_response_chars (default 12000).
    Without a view, details=True returns the compatible full graph.
    """
    if view is not None or path is not None or cursor != 0 or limit != 50 or max_response_chars is not None:
        if details:
            raise ApplicationError("Use details or a paged view, not both")
        return metadata.reference_graph_page(
            CONTEXT, object, expand_paths, max_depth, max_nodes, max_edges,
            include_tabular_sections, account_scope, snapshot_id,
            view=view or ("edges" if path is not None else "summary"), path=path, cursor=cursor, limit=limit,
            max_response_chars=12000 if max_response_chars is None else max_response_chars,
        )
    result = metadata.reference_graph(
        CONTEXT, object, expand_paths, max_depth, max_nodes, max_edges,
        include_tabular_sections, account_scope, snapshot_id,
    )
    return graph_choices(result, details=details)
