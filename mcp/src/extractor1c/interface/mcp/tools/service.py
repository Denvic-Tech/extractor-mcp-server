"""Служебные команды MCP и CLI.

Каталог навыков и локальную конфигурацию можно читать до выбора базы.
readiness и get_extractor_settings выполняются в контексте выбранной базы.
"""
from mcp.server.fastmcp.exceptions import ToolError

import extractor1c

from ....application import readiness as readiness_scenario
from ....application.extractor_settings import read_settings
from ....infrastructure.skill_catalog import get_skill_data, list_skills_data
from .. import runtime
from ..context import CONTEXT
from ..instructions import AI_SKILL_REQUIREMENTS
from ..registry import READ, base_tool, threaded_tool


@threaded_tool(annotations=READ)
def list_bases() -> list[dict]:
    """List configured direct bases or all DCC connectors accessible to this installation."""
    return runtime.bases()


@threaded_tool(annotations=READ)
def health() -> dict:
    """Check local configuration; does not test the 1C connection."""
    settings = runtime.settings()
    return {
        "configured": (bool(settings.dcc_url and settings.dcc_user and settings.dcc_password)
                       if settings.transport == "dcc"
                       else bool(settings.bases or settings.bases_file or (settings.url and settings.user))),
        "transport": settings.transport,
        "tlsVerification": not settings.allow_http_dev,
        "mutualTls": bool(settings.client_cert and settings.client_key),
        "operationStoreConfigured": bool(settings.operation_db),
    }


@threaded_tool(annotations=READ)
@base_tool
def readiness() -> dict:
    """Verify that the MCP service can reach and authenticate to the 1C API."""
    # Версии читаются из пакета при каждом вызове: номер релиза MCP и версия
    # контракта EPA независимы и не подменяют друг друга.
    target = runtime._target.get()
    result = readiness_scenario.readiness(
        CONTEXT, mcp_version=extractor1c.__version__,
        expected_methods_version=extractor1c.EPA_CONTRACT_VERSION, message=AI_SKILL_REQUIREMENTS,
    )
    return {**result, "baseId": target.base_id, "transport": target.settings.transport}


@threaded_tool(annotations=READ)
@base_tool
def get_extractor_settings() -> dict:
    """Read Extractor settings live via HTTP or from the last DCC connector snapshot."""
    return read_settings(CONTEXT)


@threaded_tool(annotations=READ)
def list_skills() -> dict:
    """List project skills from Markdown files. Call this to find skill IDs and documents to read with get_skill."""
    return list_skills_data()


@threaded_tool(annotations=READ)
def get_skill(skill_id: str, document: str = "SKILL.md", section: str | None = None,
              if_sha256: str | None = None) -> dict:
    """Read a skill document or exact Markdown heading; reuse cached text if sha256 matches."""
    try:
        return get_skill_data(skill_id, document, section=section, if_sha256=if_sha256)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
