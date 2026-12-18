"""Ранняя проверка возможностей EPA до того, как сценарий что-либо изменит."""
from ..domain.epa.capabilities import CAPABILITY_REQUIRED, PublishedEpa
from ..domain.epa.errors import ProjectsApiError
from ..domain.projects.payloads import (
    missing_project_setting_flags, uses_project_creation_defaults, with_legacy_project_defaults,
)
from .errors import ApplicationError, GatewayError
from .ports import CallApi


def published_epa(call_api: CallApi) -> PublishedEpa:
    """Одно чтение service/readiness выбранной базы."""
    return PublishedEpa.from_readiness(call_api("service/readiness", {}))


def require_capabilities(call_api: CallApi, *names: str, epa: PublishedEpa | None = None) -> PublishedEpa:
    """Остановить сценарий, если EPA не объявила хотя бы одну из возможностей."""
    if epa is None:
        epa = published_epa(call_api)
    missing = epa.first_missing(*names)
    if missing is not None:
        raise ApplicationError(CAPABILITY_REQUIRED[missing])
    return epa


def project_settings_payload(payload: dict, call_api: CallApi,
                             epa: PublishedEpa | None = None) -> dict:
    """Keep the original defaults for EPA without settings inheritance."""
    if not missing_project_setting_flags(payload):
        return payload
    if epa is None:
        try:
            epa = published_epa(call_api)
        except (GatewayError, ProjectsApiError) as exc:
            # Old publications may not expose readiness. Other failures
            # provide no basis for submitting an operation.
            if exc.status not in {400, 404}:
                raise
            return with_legacy_project_defaults(payload)
    # Earlier EPA validates a closed definition with both Boolean flags.
    # On modern EPA omitted flags are deliberate: 1C applies base settings.
    if (epa.supports("extractor_settings_full")
            or epa.supports("project_creation_defaults_inherited")
            or (epa.supports("project_creation_defaults") and uses_project_creation_defaults(payload))):
        return payload
    return with_legacy_project_defaults(payload)


def require_kafka_schemas(call_api: CallApi) -> None:
    epa = require_capabilities(call_api, "kafka_schemas")
    version = epa.version_tuple()
    if version is None or version < (3, 3, 7):
        raise ApplicationError(CAPABILITY_REQUIRED["kafka_schemas"])
