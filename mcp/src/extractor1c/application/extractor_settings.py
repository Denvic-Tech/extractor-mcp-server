"""Чтение общих настроек выбранной базы через HTTP или DCC."""
import re

from ..domain.epa.capabilities import PublishedEpa
from .capabilities import require_capabilities
from .errors import ApplicationError
from .ports import AppContext


# Старые снимки DCC могли быть опубликованы до фильтрации на стороне 1С.
_SENSITIVE_KEY = re.compile(
    r"пользовател|пароль|логин|токен|секрет|ключдоступа|строкасоединения|"
    r"user|password|passwd|login|token|secret|credential|apikey|accesskey|privatekey|connectionstring"
)
_KEY_SEPARATORS = str.maketrans("", "", "_- ")
NAMING_MODE_KEY = "СпособИменованияОбъектов"


def read_settings(ctx: AppContext, *, epa: PublishedEpa | None = None) -> dict:
    """Вернуть настройки базы и время снимка при чтении через DCC."""
    if ctx.transport == "dcc":
        response = ctx.read_connector_settings()
        return {**settings_response(response), "source": response["source"]}
    require_capabilities(ctx.call, "extractor_settings", epa=epa)
    return settings_response(ctx.call("settings/get", {}))


def settings_response(response: object) -> dict:
    """Проверить контейнер настроек независимо от набора полей."""
    values = response.get("settings") if isinstance(response, dict) else None
    if not isinstance(values, dict):
        raise ApplicationError("Invalid extractor settings response; settings must be an object")
    settings = _without_sensitive_keys(values)
    if settings.get(NAMING_MODE_KEY) == "":
        settings[NAMING_MODE_KEY] = "Имя"
    return {"settings": settings}


def _without_sensitive_keys(value):
    if isinstance(value, dict):
        return {
            key: _without_sensitive_keys(item)
            for key, item in value.items()
            if not _SENSITIVE_KEY.search(key.casefold().translate(_KEY_SEPARATORS))
        }
    if isinstance(value, list):
        return [_without_sensitive_keys(item) for item in value]
    return value
