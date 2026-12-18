"""Инструменты MCP. Импорт модуля регистрирует его инструменты в сервере.

Модули тонкие: разбор аргументов и вызов сценария из ``application``.
Имена, параметры и описания инструментов — публичный контракт сервера.
"""
from . import service, metadata, projects, s3_csv, schedules, execution, operations  # noqa: F401
