"""Settings transport, closed requests and safe output projection."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from extractor1c.application.extractor_settings import read_settings
from extractor1c.application.errors import ApplicationError
from extractor1c.domain.epa.contract import validate_request
from extractor1c.domain.epa.errors import ProjectsApiError
from extractor1c.infrastructure.dcc import DccClient
from extractor1c.infrastructure.onec_http import ProjectsApiClient
from extractor1c.infrastructure.settings import ApiSettings
from extractor1c.infrastructure.targets import Target
from extractor1c.interface.mcp import runtime
from extractor1c.interface.mcp.context import CONTEXT


def context(values, transport="direct_http", capabilities=None):
    call = Mock(side_effect=[{"capabilities": capabilities if capabilities is not None else ["extractor_settings"]},
                             {"settings": values}])
    snapshot = Mock(return_value={"settings": values, "source": {"type": "dcc_connector", "timestamp": None}})
    return SimpleNamespace(transport=transport, call=call, read_connector_settings=snapshot)


@pytest.mark.parametrize("transport", ["direct_http", "dcc"])
@pytest.mark.parametrize("naming_mode, expected_mode", [("", "Имя"), ("Имя", "Имя"), ("SQL", "SQL"), (None, None)])
def test_settings_passes_server_fields_and_filters_sensitive_keys(transport, naming_mode, expected_mode):
    settings = {
        "СпособИменованияОбъектов": expected_mode,
        "ВыгружатьГуидыСсылочныхТипов": False,
        "ИсключениеПолейПоТипу": [{"xml": "<Type/>"}],
        "ДополнительнаяНастройка": [{"Включено": False, "Порог": 0, "Описание": None}],
    }
    values = {
        **settings,
        "СпособИменованияОбъектов": naming_mode,
        "ЦУМРестЛогин": "private",
        "ПользователиОбновления": ["private"],
        "ПользовательскиеДанные": [{"Значение": "private"}],
        "ПроксиПароль": "secret",
        "connectionString": "private",
        "ДополнительнаяНастройка": [{**settings["ДополнительнаяНастройка"][0], "API_KEY": "secret"}],
    }
    ctx = context(values, transport=transport, capabilities=["extractor_settings", "extractor_settings_full"])
    result = read_settings(ctx)
    assert result["settings"] == settings
    assert values["СпособИменованияОбъектов"] == naming_mode
    assert "secret" not in str(result) and "private" not in str(result)
    if transport == "dcc":
        ctx.call.assert_not_called()
        ctx.read_connector_settings.assert_called_once_with()
        assert result["source"] == {"type": "dcc_connector", "timestamp": None}
    else:
        assert ctx.call.call_args.args == ("settings/get", {})
        ctx.read_connector_settings.assert_not_called()


@pytest.mark.parametrize("values", [{}, {"ФункцияВычисленияУникальногоИдентификатора": "Уникальный идентификатор"}])
def test_full_capability_accepts_filtered_response_and_native_value_types(values):
    ctx = context(values, capabilities=["extractor_settings", "extractor_settings_full"])
    assert read_settings(ctx) == {"settings": values}


@pytest.mark.parametrize("values", [None, [], "invalid"])
@pytest.mark.parametrize("transport", ["direct_http", "dcc"])
def test_missing_or_invalid_settings_fail_closed(values, transport):
    with pytest.raises(ApplicationError, match="Invalid extractor settings"):
        read_settings(context(values, transport=transport))


def test_old_epa_stops_before_settings_request():
    ctx = context({}, capabilities=[])
    with pytest.raises(ApplicationError, match="update EPA"):
        read_settings(ctx)
    assert ctx.call.call_count == 1


def dcc_client(connector):
    session = Mock()
    session.request.side_effect = [
        Mock(status_code=200, json=Mock(return_value={"data": {"access_token": "token"}})),
        Mock(status_code=200, json=Mock(return_value={"data": connector}))]
    config = ApiSettings(_env_file=None, transport="dcc", dcc_url="https://dcc.test", dcc_user="test", dcc_password="test")
    return DccClient(config, session), session


def test_dcc_connector_roundtrip_uses_selected_base_without_tasks(monkeypatch):
    base_id = str(uuid4())
    values = {"СпособИменованияОбъектов": "SQL", "ДополнительнаяНастройка": False}
    connector = {"id_connector": base_id, "timestamp": "2026-11-26T06:19:51Z", "info": "private",
                 "data": {"settings": {**values, "Пароль": "secret"}, "license": "private", "token": "private"}}
    api, session = dcc_client(connector)
    monkeypatch.setattr(runtime, "DccClient", lambda settings: api)
    token = runtime._target.set(Target(api.settings, base_id, "test-scope"))
    try:
        result = read_settings(CONTEXT)
    finally:
        runtime._target.reset(token)
    assert result == {"settings": values, "source": {"type": "dcc_connector", "connectorId": base_id,
                                                     "timestamp": connector["timestamp"]}}
    calls = session.request.call_args_list
    assert len(calls) == 2  # login, then one GET; no readiness or operation submission
    assert calls[1].args == ("GET", "https://dcc.test/api/v2/connectors/" + base_id)
    assert "json" not in calls[1].kwargs


@pytest.mark.parametrize("bad_connector", [None, {}, {"id_connector": str(uuid4())},
                                         {"data": {}}, {"data": {"settings": None}}])
def test_dcc_rejects_missing_settings_and_wrong_connector(bad_connector):
    base_id = str(uuid4())
    if isinstance(bad_connector, dict) and "data" in bad_connector:
        bad_connector = {**bad_connector, "id_connector": base_id}
    api, _ = dcc_client(bad_connector)
    with pytest.raises(ProjectsApiError):
        api.read_connector_settings(base_id)


def test_dcc_failure_does_not_fall_back_or_expose_upstream(monkeypatch):
    config = ApiSettings(_env_file=None, transport="dcc")
    monkeypatch.setattr(runtime, "DccClient", Mock(side_effect=ProjectsApiError(403, "secret")))
    token = runtime._target.set(Target(config, str(uuid4()), "test-scope"))
    try:
        with pytest.raises(ApplicationError, match="Cannot read DCC connector settings") as caught:
            read_settings(CONTEXT)
    finally:
        runtime._target.reset(token)
    assert "secret" not in str(caught.value)


def test_settings_wire_route_reuses_readiness_without_changing_ordinary_readiness():
    session = Mock()
    session.post.return_value = Mock(status_code=200, headers={})
    session.post.return_value.json.return_value = {"settings": {}}
    api = ProjectsApiClient(ApiSettings(url="https://example.test/base/hs/extractor-projects/v1", user="test"), session)
    api.call("settings/get", {})
    assert session.post.call_args.args[0].endswith("/service/readiness")
    assert session.post.call_args.kwargs["json"] == {"extractorSettings": True}
    api.call("service/readiness", {})
    assert session.post.call_args.kwargs["json"] == {}
    with pytest.raises(ValueError):
        validate_request("settings/get", {"key": "ПроксиПароль"})
