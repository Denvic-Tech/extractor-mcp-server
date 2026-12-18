"""Команды CSV в S3, общие для MCP и CLI."""
from typing import Any

from ....application import s3_csv
from ....domain.projects.s3_csv import S3Change, S3Preview
from ..context import CONTEXT
from ..registry import READ, WRITE, base_tool, threaded_tool
from ._shared import _commit


@threaded_tool(annotations=READ, forbid_unknown=True)
@base_tool
def get_s3_csv_connection(connection_name: str) -> Any:
    """Read CSV options, metadata format and hierarchy of a shared S3 connection without credentials."""
    return s3_csv.get_connection(CONTEXT, connection_name)


@threaded_tool(annotations=READ, forbid_unknown=True)
@base_tool
def preview_s3_csv_connection(change: S3Change) -> Any:
    """Preview shared S3 CSV options for all affected projects before applying the plan."""
    return s3_csv.preview_connection(CONTEXT, change)


@threaded_tool(annotations=WRITE, forbid_unknown=True)
@base_tool
def set_s3_csv_connection(plan_id: str, operation_id: str) -> Any:
    """Apply a confirmed shared S3 CSV connection plan once. Read the connection again after saving."""
    return _commit(plan_id, operation_id, "s3_connection")


@threaded_tool(annotations=READ, forbid_unknown=True)
@base_tool
def preview_s3_csv(request: S3Preview) -> Any:
    """Check a saved project by projectName or a draft. Return paths and optional UTF-8 YAML/JSON with SHA-256 without writes."""
    return s3_csv.preview_csv(CONTEXT, request)
