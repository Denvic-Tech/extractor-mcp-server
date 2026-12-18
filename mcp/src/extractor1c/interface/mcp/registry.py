"""Регистрация общих команд Экстрактора для FastMCP и консоли."""
import asyncio
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
import inspect
import os
from typing import Annotated, Callable, Literal, ParamSpec, TypeVar

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from ... import __version__
from ...application.errors import ApplicationError, LicenseRejected
from . import runtime
from .instructions import SERVER_INSTRUCTIONS

# FastMCP при host=127.0.0.1 сам включает localhost-only DNS-rebinding защиту
# (allowed_hosts=127.0.0.1/localhost), из-за чего опубликованный по внешнему хосту
# эндпоинт /mcp отвечает 421 Invalid Host header. Задаём защиту явно: по умолчанию
# выключена (наружу торчит только Caddy, контейнер — во внутренней сети), но её
# можно ужесточить, перечислив разрешённые Host в EXTRACTOR_PROJECTS_ALLOWED_HOSTS
# через запятую, напр. "mcp.example.test". Caddy пробрасывает исходный Host, так
# что при включении значение должно совпадать с доменом, иначе будет 421.
_allowed_hosts = [h.strip() for h in os.getenv("EXTRACTOR_PROJECTS_ALLOWED_HOSTS", "").split(",") if h.strip()]
_transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=bool(_allowed_hosts),
    allowed_hosts=_allowed_hosts,
    allowed_origins=[f"http://{h}" for h in _allowed_hosts] + [f"https://{h}" for h in _allowed_hosts],
)

mcp = FastMCP("extractor1c", instructions=SERVER_INSTRUCTIONS,
              host="127.0.0.1", port=8001,
              stateless_http=True, json_response=True,
              transport_security=_transport_security)
# У FastMCP нет публичного параметра версии сервера: без этой строки клиент
# увидел бы версию библиотеки mcp. Совместимость закрепляет tests/test_tool_contract.py.
mcp._mcp_server.version = __version__

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True)

_Parameters = ParamSpec("_Parameters")
_Result = TypeVar("_Result")


@dataclass(frozen=True)
class Command:
    """Описание команды для CLI, полученное при регистрации инструмента.

    handler выполняет те же проверки базы и обработку ошибок, что и MCP.
    arguments хранит модель Pydantic с типами и значениями по умолчанию.
    write помечает в справке действия записи по аннотации инструмента.
    """

    handler: Callable
    arguments: type[BaseModel]
    write: bool


commands: dict[str, Command] = {}


class LicenseRejectedToolError(ToolError):
    """Confirmed refusal by the 1C license gate, before any project/table write."""

    def __init__(self, result):
        self.result = result
        super().__init__(str(LicenseRejected(result)))


@contextmanager
def reported_to_client():
    """Показать отказ сценария клиенту MCP как ``ToolError`` с тем же текстом."""
    try:
        yield
    except LicenseRejected as exc:
        raise LicenseRejectedToolError(exc.result) from None
    except ApplicationError as exc:
        raise ToolError(str(exc)) from None


def tool_errors(function: Callable[_Parameters, _Result]) -> Callable[_Parameters, _Result]:
    """Обернуть функцию интерфейса так, чтобы отказы сценариев доходили до клиента."""
    @wraps(function)
    def guarded(*args: _Parameters.args, **kwargs: _Parameters.kwargs) -> _Result:
        with reported_to_client():
            return function(*args, **kwargs)

    guarded._reports_tool_errors = True
    return guarded


def _forbid_unknown_arguments(registered) -> None:
    """Закрыть схему аргументов инструмента до любого обращения к 1С.

    Модель аргументов FastMCP по умолчанию молча отбрасывает лишние поля, а
    публичной настройки для этого нет, поэтому правим созданную модель.
    """
    argument_model = registered.fn_metadata.arg_model
    argument_model.model_config = {**argument_model.model_config, "extra": "forbid"}
    argument_model.model_rebuild(force=True)
    registered.parameters = argument_model.model_json_schema()


def threaded_tool(
    *, annotations: ToolAnnotations, forbid_unknown: bool = False,
) -> Callable[[Callable[_Parameters, _Result]], Callable[_Parameters, _Result]]:
    """Зарегистрировать синхронную команду и асинхронный обработчик MCP.

    Ожидание DCC занимает рабочий поток. asyncio.to_thread переносит
    в него контекст пользователя и базы, освобождая цикл обработки MCP.
    """
    def register(function: Callable[_Parameters, _Result]) -> Callable[_Parameters, _Result]:
        guarded = function if getattr(function, "_reports_tool_errors", False) else tool_errors(function)
        # FastMCP читает аннотации в контексте модуля-обёртки; передаём уже вычисленные.
        guarded.__signature__ = inspect.signature(guarded, eval_str=True)

        @wraps(guarded)
        async def execute(*args: _Parameters.args, **kwargs: _Parameters.kwargs) -> _Result:
            return await asyncio.to_thread(guarded, *args, **kwargs)

        mcp.tool(annotations=annotations)(execute)
        registered = mcp._tool_manager.get_tool(function.__name__)
        assert registered is not None
        if forbid_unknown:
            _forbid_unknown_arguments(registered)
        # Берём окончательную модель после закрытия схемы. Консоли нужен
        # синхронный обработчик, а MCP выполняет его через asyncio.to_thread.
        commands[function.__name__] = Command(
            guarded, registered.fn_metadata.arg_model, annotations.readOnlyHint is not True,
        )
        return guarded

    return register


ExpectedTransport = Annotated[Literal["direct_http", "dcc"] | None, Field(
    description="Transport selected for the requested 1C base. Supply with explicit base_id.",
)]


def base_tool(function):
    """Проверить ожидаемый транспорт и закрепить выбранную базу до выхода из вызова.

    Вложенные сценарии используют один Target. Сброс по токену в finally
    восстанавливает прежний контекст и при исключении.
    """
    @wraps(function)
    def wrapped(*args, base_id: str | None = None,
                expected_transport: ExpectedTransport = None, **kwargs):
        with reported_to_client():
            target = runtime.select_target(base_id, expected_transport)
            token = runtime._target.set(target)
            try:
                return function(*args, **kwargs)
            finally:
                runtime._target.reset(token)

    signature = inspect.signature(function, eval_str=True)
    wrapped.__signature__ = signature.replace(parameters=[*signature.parameters.values(),
        inspect.Parameter("base_id", inspect.Parameter.KEYWORD_ONLY, default=None,
                          annotation=str | None),
        inspect.Parameter("expected_transport", inspect.Parameter.KEYWORD_ONLY, default=None,
                          annotation=ExpectedTransport)])
    wrapped.__annotations__ = {**inspect.get_annotations(function, eval_str=True),
                               "base_id": str | None, "expected_transport": ExpectedTransport}
    wrapped._reports_tool_errors = True
    return wrapped
