"""Постраничная выдача и разбор списочных ответов 1С."""
import json
from typing import Any


def list_payload(value: Any, *keys: str) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in keys:
            items = value.get(key)
            if isinstance(items, list):
                return items
    return []


def page(items: list[Any], cursor: int, limit: int) -> dict[str, Any]:
    if cursor < 0:
        raise ValueError("cursor must be nonnegative")
    if limit < 1 or limit > 200:
        raise ValueError("limit must be between 1 and 200")
    selected = items[cursor:cursor + limit]
    next_cursor = cursor + len(selected)
    return {
        "items": selected,
        "total": len(items),
        "nextCursor": next_cursor if next_cursor < len(items) else None,
    }


def bounded_page(items: list[Any], cursor: int, total: int, context: dict[str, Any],
                 budget: int) -> dict[str, Any]:
    """Apply a compact JSON character budget to an already selected window."""
    def compact_length(value: Any) -> int:
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    def envelope(count: int, budget_limited: bool) -> dict[str, Any]:
        next_cursor = cursor + count if cursor + count < total else None
        reasons = []
        if context["sourceTruncated"]:
            reasons.append("source_limits")
        if budget_limited:
            reasons.append("response_budget" if count else "item_exceeds_response_budget")
        elif next_cursor is not None:
            reasons.append("page_limit")
        return {
            **context, "items": [], "total": total, "nextCursor": next_cursor,
            "truncated": bool(reasons), "truncationReasons": reasons,
            "complete": context["sourceComplete"] and cursor == 0 and not reasons,
        }

    sizes = [0]
    for index, item in enumerate(items):
        sizes.append(sizes[-1] + compact_length(item) + (1 if index else 0))
    for count in range(len(items), -1, -1):
        response = envelope(count, count < len(items))
        if compact_length(response) + sizes[count] <= budget:
            response["items"] = items[:count]
            return response
    raise ValueError("max_response_chars is too small for the response metadata")
