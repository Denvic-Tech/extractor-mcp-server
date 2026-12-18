"""Среда выполнения сервера: настройки, выбранная база, журнал операций и маршрут до 1С.

Единственное место, где порты приложения связываются с конкретными адаптерами.
Выбранная база и идентификатор операции живут в ``ContextVar``: каждый запрос
и каждый рабочий поток видят только свои значения.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import requests

from ...application.errors import ApplicationError, GatewayError, LicenseRejected
from ...domain.epa.errors import DccOperationPending, ProjectsApiError, failure_advice
from ...infrastructure import settings as config
from ...infrastructure.dcc_metadata import DccMetadataClient, MetadataResource
from ...infrastructure.dcc import DccClient
from ...infrastructure.expiring_keys import ExpiringKeys
from ...infrastructure.onec_http import ProjectsApiClient
from ...infrastructure.operation_store import OperationStore
from ...infrastructure.settings import ApiSettings
from ...infrastructure.targets import Target, call_target, get_target_operation, list_bases, resolve_target
from ..http.auth import authenticated_principal

_target: ContextVar[Target | None] = ContextVar("extractor_target", default=None)
_operation_id: ContextVar[str | None] = ContextVar("extractor_operation_id", default=None)

# A capability read is an optimization, never authority to write. Native EPA
# still checks the actual receiver immediately before side effects, including
# after an extension downgrade. Keys contain only existing scoped identities;
# no credential, endpoint or response is persisted or exposed in this cache.
_direct_capability_keys = ExpiringKeys(ttl=60.0, capacity=256)
_direct_capabilities = _direct_capability_keys.entries


_local_settings: ContextVar[ApiSettings | None] = ContextVar("local_settings", default=None)


@contextmanager
def local_settings(env_file: Path, route: str | None):
    """На время команды CLI привязать маршрут и пути к выбранной установке.

    env_file задаёт расположение .env и каталог для относительных путей.
    Явно выбранный route имеет приоритет над окружением и файлом. Отдельный
    контекст позволяет вызывать CLI из Python без изменения окружения процесса.
    """
    overrides = {"transport": route} if route else {}
    current = ApiSettings(_env_file=env_file, **overrides)
    for name in ("bases_file", "operation_db", "ca_bundle", "client_cert", "client_key"):
        value = getattr(current, name)
        if value:
            setattr(current, name, str(env_file.parent / Path(value).expanduser()))
    token = _local_settings.set(current)
    try:
        yield
    finally:
        _local_settings.reset(token)


def settings() -> ApiSettings:
    """Вернуть настройки текущей команды CLI или перечитать настройки MCP."""
    try:
        return _local_settings.get() or ApiSettings(_env_file=config.ENV_FILE)
    except ValueError:
        raise ApplicationError("Cannot read MCP connection settings; check transport configuration") from None


def bases() -> list[dict]:
    current = settings()
    try:
        return list_bases(current)
    except ProjectsApiError as exc:
        raise ApplicationError(f"Cannot list bases; transport={current.transport}; HTTP {exc.status}") from None
    except requests.RequestException as exc:
        raise ApplicationError(f"Cannot list bases; transport={current.transport}; {type(exc).__name__}") from None
    except ValueError:
        raise ApplicationError(f"Cannot list bases; transport={current.transport}; check configuration and access") from None


def select_target(base_id: str | None, expected_transport: str | None = None) -> Target:
    current = settings()
    transport = current.transport
    if expected_transport is not None:
        if expected_transport != transport:
            raise ApplicationError(f"Requested transport={expected_transport} is unavailable on this MCP instance; "
                                   f"configured transport={transport}. No request sent to the base.")
        if not base_id:
            raise ApplicationError(f"Select an explicit base_id from list_bases; transport={transport}.")
    try:
        return resolve_target(current, base_id)
    except ProjectsApiError as exc:
        raise ApplicationError(f"Cannot select base; transport={transport}; HTTP {exc.status}") from None
    except requests.RequestException as exc:
        raise ApplicationError(f"Cannot select base; transport={transport}; {type(exc).__name__}") from None
    except ValueError:
        raise ApplicationError("Cannot select base; call list_bases and choose an accessible base_id; "
                               f"transport={transport}") from None


def _capability_key() -> tuple[str, str] | None:
    target = _target.get()
    return (target.identity, authenticated_principal.get()) if target is not None else None


def _forget_direct_capability() -> None:
    _direct_capability_keys.discard(_capability_key())


def _remember_direct_capability(build: Any) -> None:
    capabilities = build.get("capabilities") if isinstance(build, dict) else None
    key = _capability_key()
    if key is None or not isinstance(capabilities, list) or "direct_sql_operations" not in capabilities:
        return
    _direct_capability_keys.add(key)


def _has_direct_capability() -> bool:
    return _capability_key() in _direct_capability_keys


@lru_cache(maxsize=256)
def _operation_store(path: str) -> OperationStore:
    return OperationStore(path)


def operation_store() -> OperationStore:
    """Выбрать журнал по адресу установки, маршруту, базе и пользователю.

    CLI и stdio используют локальный контекст, а HTTP дополнительно разделяет
    состояние по вызывающему клиенту. Одинаковый путь нужен для чтения плана
    или результата операции из следующего процесса.
    """
    path = Path(settings().operation_db).expanduser()
    if not path.is_absolute():
        # Anchor state to the installation config, independent of an AI
        # client's working directory or the directory used to start Python.
        path = config.ENV_FILE.parent / path
    path = path.resolve()
    target = _target.get()
    principal = authenticated_principal.get()
    if target is not None:
        digest = sha256((target.identity + "\0" + principal).encode()).hexdigest()
        return _operation_store(str(path.with_name(path.stem + "-" + digest + path.suffix)))
    return _operation_store(str(path))


def call_api(route: str, body: dict) -> Any:
    """Вызвать маршрут EPA выбранной базы; отказ 1С становится ``GatewayError``."""
    target = _target.get()
    transport = target.settings.transport if target is not None else "direct_http"
    try:
        if target is not None:
            on_accepted = operation_store().remember_relay if transport == "dcc" else None
            return call_target(target, route, body, operation_id=_operation_id.get(), on_accepted=on_accepted)
        with requests.Session() as session:
            session.trust_env = False
            return ProjectsApiClient(settings(), session).call(route, body)
    except DccOperationPending as exc:
        operation_store().remember_relay(exc.operation_id, route, exc.task_id)
        details = f"; last upstream status {exc.last_error.status}" if exc.last_error else ""
        raise GatewayError(
            f"DCC operation pending: operation_id={exc.operation_id}; transport=dcc{details}; "
            "query get_operation_status on the same base_id.",
            status=exc.status) from None
    except ProjectsApiError as exc:
        if exc.rejected_before_write:
            raise LicenseRejected(exc.rejection()) from None
        details = f"1C API HTTP {exc.status}; {exc.describe(route)}; transport={transport}"
        raise GatewayError(details, status=exc.status, code=exc.code, error_id=exc.error_id) from None
    except requests.RequestException as exc:
        advice = failure_advice(route, 502)
        raise GatewayError(f"1C connection failed ({type(exc).__name__}); transport={transport}. {advice}",
                           status=502) from None


def project_row_schema(project_id: str, row_id: int, **options: Any) -> dict[str, Any]:
    """Настройки строки хранятся в DCC. Для прямого подключения нет подмены транспорта."""
    target = _target.get()
    if target is None or target.settings.transport != "dcc":
        raise ApplicationError("Project row schemas require DCC transport")
    try:
        with DccClient(target.settings) as api:
            return api.project_row_schema(target.base_id, project_id, row_id, **options)
    except ProjectsApiError as exc:
        advice = {
            409: "Read the current version and check the operation_id before retrying",
            422: "Check Kafka receiver, ValueSubject, ValueSchemaType and Avro record",
            404: "Check the DCC project UUID, row identifier and server version",
        }.get(exc.status, "Read the row before retrying the same operation_id")
        raise GatewayError(f"DCC row schema HTTP {exc.status}. {advice}",
                           status=exc.status, code="DCC_ROW_SCHEMA_ERROR") from None


def read_connector_settings() -> dict[str, Any]:
    """Read saved connector settings on the selected DCC route only."""
    target = _target.get()
    if target is None or target.settings.transport != "dcc":
        raise ApplicationError("Connector settings require DCC transport")
    try:
        with DccClient(target.settings) as api:
            return api.read_connector_settings(target.base_id)
    except ProjectsApiError as exc:
        raise ApplicationError(f"Cannot read DCC connector settings; transport=dcc; HTTP {exc.status}") from None
    except (ValueError, requests.RequestException):
        raise ApplicationError("Cannot read DCC connector settings; transport=dcc; "
                               "check access and synchronize Extractor with DCC") from None


def relay_operation(operation_id: str) -> dict[str, Any]:
    """Состояние операции в DCC для выбранной базы."""
    try:
        return get_target_operation(_target.get(), operation_id)
    except requests.RequestException:
        raise ProjectsApiError(502, "DCC transport unavailable; verify operation state before retry") from None


def _read_dcc_metadata(
    resource: MetadataResource,
    snapshot_id: str | None = None,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read the selected DCC base's snapshot; errors never select another route."""
    target = _target.get()
    if target is None or target.settings.transport != "dcc":
        raise ApplicationError("Metadata snapshots require DCC transport")
    try:
        with DccMetadataClient(target.settings) as api:
            return api.read(target.base_id, resource, snapshot_id=snapshot_id, params=params, body=body)
    except (ValueError, ProjectsApiError) as exc:
        status = exc.status if isinstance(exc, ProjectsApiError) else 422
        raise GatewayError(
            f"DCC metadata HTTP {status}; check snapshot and parameters; no transport fallback.",
            status=status, code="DCC_METADATA_UNAVAILABLE") from None
