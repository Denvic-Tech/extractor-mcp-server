"""Isolation and conservative asynchronous reconciliation of selected bases."""
import inspect
from pathlib import Path
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
import requests
from mcp.server.fastmcp.exceptions import ToolError

from extractor1c import mcp_server as server
from extractor1c.interface.http.auth import authenticated_principal
from extractor1c.infrastructure.settings import ApiSettings
from extractor1c.domain.epa.errors import DccOperationPending
from extractor1c.infrastructure.targets import Target, resolve_target


def settings(tmp_path):
    return ApiSettings(_env_file=None, operation_db=str(tmp_path / "operations.sqlite"),
                       bases=[{"base_id": "a", "url": "https://a.test", "user": "u", "password": "p"},
                              {"base_id": "b", "url": "https://b.test", "user": "u", "password": "p"}])


def test_base_selection_is_explicit_and_routes_all_nested_calls(tmp_path, monkeypatch):
    config = settings(tmp_path)
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    calls = []
    monkeypatch.setattr(server.runtime, "call_target", lambda target, route, body, **kwargs:
                        calls.append((target.base_id, route)) or [])
    with pytest.raises(ToolError, match="choose an accessible"):
        server.list_projects()
    assert server.list_projects(base_id="b") == []
    assert calls == [("b", "projects/list")]
    assert server._target.get() is None
    assert "base_id" in inspect.signature(server.list_projects).parameters


def test_transport_mismatch_stops_all_base_tools_before_lookup(tmp_path, monkeypatch):
    config = ApiSettings(_env_file=None, transport="dcc", operation_db=str(tmp_path / "ops.sqlite"))
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    lookup = Mock()
    monkeypatch.setattr(server.runtime, "resolve_target", lookup)

    with pytest.raises(ToolError, match="transport=direct_http.*configured transport=dcc.*No request sent"):
        server.readiness(base_id="erp", expected_transport="direct_http")
    with pytest.raises(ToolError, match="transport=direct_http.*configured transport=dcc.*No request sent"):
        server.list_projects(base_id="erp", expected_transport="direct_http")
    with pytest.raises(ToolError, match="explicit base_id.*transport=dcc"):
        server.readiness(expected_transport="dcc")
    lookup.assert_not_called()


def test_publication_readiness_uses_the_confirmed_http_target(tmp_path, monkeypatch):
    publication = "https://erp.example.test/demo/hs/extractor-projects/v1"
    config = ApiSettings(_env_file=None, operation_db=str(tmp_path / "ops.sqlite"), bases=[
        {"base_id": "erp", "name": "ERP Demo", "url": publication, "user": "operator"},
        {"base_id": "other", "name": "ERP Demo", "url": "https://other.example.test", "user": "operator"},
    ])
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    session = MagicMock()
    session.__enter__.return_value = session
    session.post.side_effect = [
        Mock(status_code=200, headers={}, json=lambda: {"methodsVersion": "3.3.6"}),
        Mock(status_code=200, headers={}, json=lambda: []),
    ]
    monkeypatch.setattr(server.runtime.requests, "Session", lambda: session)

    with pytest.raises(ToolError, match="choose an accessible base_id.*transport=direct_http"):
        server.readiness(base_id="ERP Demo", expected_transport="direct_http")
    session.post.assert_not_called()
    result = server.readiness(base_id="erp", expected_transport="direct_http")
    assert (result["baseId"], result["transport"], result["oneCMethodsVersion"]) == ("erp", "direct_http", "3.3.6")
    assert [call.args[0] for call in session.post.call_args_list] == [
        publication + "/service/readiness", publication + "/connections/list",
    ]
    session.request.assert_not_called()


def test_dcc_gateway_timeout_preserves_504_and_never_uses_direct_http(tmp_path, monkeypatch):
    connector = str(uuid4())
    config = ApiSettings(_env_file=None, transport="dcc", dcc_url="https://dcc.example.test", dcc_user="u",
                         dcc_password="p", operation_db=str(tmp_path / "ops.sqlite"))
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    session = MagicMock()
    gateway_timeout = requests.Response()
    gateway_timeout.status_code = 504
    gateway_timeout._content = b"<html>Gateway Timeout</html>"
    login = Mock(status_code=200, json=lambda: {"data": {"access_token": "token"}})
    session.request.side_effect = [
        login,
        Mock(status_code=200, json=lambda: {"data": [{"id_connector": connector, "name": "ERP Demo",
            "client_contract": "extractor-1c/2.0", "supported_commands": ["mcp"]}]}),
        login,
        gateway_timeout,
    ]
    monkeypatch.setattr(server.runtime.requests, "Session", lambda: session)

    with pytest.raises(ToolError, match="DCC operation pending.*transport=dcc.*status 504"):
        server.readiness(base_id=connector, expected_transport="dcc")
    assert len(session.request.call_args_list) == 4
    submitted = session.request.call_args_list[-1]
    assert submitted.args[1] == f"https://dcc.example.test/api/v2/connectors/{connector}/mcp/operations"
    assert submitted.kwargs["json"]["method"] == "service/readiness"
    session.post.assert_not_called()


def test_store_is_partitioned_by_base_and_authenticated_principal(tmp_path):
    config = settings(tmp_path)
    a, b = resolve_target(config, "a"), resolve_target(config, "b")
    original_settings = server.runtime.ApiSettings
    server.runtime.ApiSettings = lambda **kwargs: config
    try:
        paths = []
        for target, principal in [(a, "client1"), (b, "client1"), (a, "client2")]:
            t = server._target.set(target)
            p = authenticated_principal.set(principal)
            try:
                paths.append(server.operation_store().path)
            finally:
                authenticated_principal.reset(p)
                server._target.reset(t)
        assert len(set(paths)) == 3
    finally:
        server.runtime.ApiSettings = original_settings


def test_legacy_stdio_store_does_not_follow_a_changed_url_or_user(tmp_path, monkeypatch):
    config = ApiSettings(_env_file=None, operation_db=str(tmp_path / "legacy.sqlite"),
                         url="https://first.test", user="one", password="secret")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    paths = []
    for url, user in [("https://first.test", "one"), ("https://second.test", "one"),
                      ("https://first.test", "two")]:
        config = config.model_copy(update={"url": url, "user": user})
        token = server._target.set(resolve_target(config))
        try:
            paths.append(server.operation_store().path)
        finally:
            server._target.reset(token)
    assert len(set(paths)) == 3
    assert str(tmp_path / "legacy.sqlite") not in paths


def test_relative_operation_store_is_anchored_to_env_file(tmp_path, monkeypatch):
    installation = tmp_path / "installation"
    installation.mkdir()
    elsewhere = tmp_path / "agent-working-directory"
    elsewhere.mkdir()
    config = ApiSettings(_env_file=None, operation_db="state/operations.sqlite3")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    monkeypatch.setattr(server.runtime.config, "ENV_FILE", installation / ".env")
    monkeypatch.chdir(elsewhere)
    store = server.operation_store()
    assert Path(store.path) == installation / "state/operations.sqlite3"
    plan = store.create_plan("create", {"name": "saved"}, {}, 900)
    server._operation_store.cache_clear()
    monkeypatch.chdir(tmp_path)
    assert server.operation_store().get_plan(plan.plan_id).payload == {"name": "saved"}


def test_dcc_uncertain_write_recovers_same_operation_without_resubmission(tmp_path, monkeypatch):
    config = ApiSettings(_env_file=None, transport="dcc", operation_db=str(tmp_path / "ops.sqlite"))
    target = Target(config, "connector", "target-identity")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    token = server._target.set(target)
    try:
        store = server.operation_store()
        plan = store.create_plan("create", {"name": "project"}, {"valid": True}, 900)
    finally:
        server._target.reset(token)
    operation_id = str(uuid4())
    submitted = []
    def pending(selected, route, body, operation_id=None, **kwargs):
        submitted.append(operation_id)
        raise DccOperationPending(operation_id)
    monkeypatch.setattr(server.runtime, "call_target", pending)
    with pytest.raises(ToolError, match=operation_id):
        server.create_project(plan.plan_id, operation_id, base_id="connector")
    monkeypatch.setattr(server.runtime, "get_target_operation", lambda selected, identity:
                        {"operation_id": identity, "task_id": identity, "status": "completed", "result_ready": True,
                         "http_status": 200, "method": "projects/create", "result": {"created": True}})
    result = server.get_operation_status(operation_id, base_id="connector")
    assert result["status"] == "completed"
    replay = server.create_project(plan.plan_id, operation_id, base_id="connector")
    assert replay["replayed"] is True
    assert submitted == [operation_id]


def test_preview_plan_cannot_be_read_from_another_base(tmp_path, monkeypatch):
    config = settings(tmp_path)
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    token = server._target.set(resolve_target(config, "a"))
    try:
        plan = server.operation_store().create_plan("create", {"name": "x"}, {}, 900)
    finally:
        server._target.reset(token)
    with pytest.raises(ToolError, match="Plan not found"):
        server.get_project_plan(plan.plan_id, base_id="b")


@pytest.mark.parametrize("remote_status", ["queued", "running", "recovery_required", "cancelled", "failed"])
def test_remote_diagnostics_do_not_clear_uncertain_write(tmp_path, monkeypatch, remote_status):
    config = ApiSettings(_env_file=None, transport="dcc", operation_db=str(tmp_path / "ops.sqlite"))
    target = Target(config, "connector", "identity")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    token = server._target.set(target)
    try:
        store = server.operation_store()
        plan = store.create_plan("create", {"name": "project"}, {}, 900)
    finally:
        server._target.reset(token)
    operation_id = str(uuid4())
    calls = []
    def pending(*args, **kwargs):
        calls.append(kwargs["operation_id"])
        raise DccOperationPending(operation_id)
    monkeypatch.setattr(server.runtime, "call_target", pending)
    with pytest.raises(ToolError):
        server.create_project(plan.plan_id, operation_id, base_id="connector")
    monkeypatch.setattr(server.runtime, "get_target_operation", lambda *args: {
        "operation_id": operation_id, "task_id": operation_id, "method": "projects/create",
        "status": remote_status, "diagnostic": "requires review", "result_ready": remote_status == "failed",
        "http_status": 409 if remote_status == "failed" else None,
        "result": {"error": "1C refused operation"} if remote_status == "failed" else None})
    result = server.get_operation_status(operation_id, base_id="connector")
    assert result["status"] == "indeterminate"
    assert result["dcc"]["status"] == remote_status
    assert calls == [operation_id]


def test_pending_read_is_resumable_only_by_the_same_principal(tmp_path, monkeypatch):
    config = ApiSettings(_env_file=None, transport="dcc", operation_db=str(tmp_path / "ops.sqlite"))
    target = Target(config, "connector", "target")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    operation_id = str(uuid4())
    def pending(*args, **kwargs):
        raise DccOperationPending(operation_id)
    monkeypatch.setattr(server.runtime, "call_target", pending)
    principal = authenticated_principal.set("owner")
    try:
        with pytest.raises(ToolError, match=operation_id):
            server.list_projects(base_id="connector")
        monkeypatch.setattr(server.runtime, "get_target_operation", lambda *args:
                            {"task_id": operation_id, "status": "completed", "result_ready": True, "http_status": 200,
                             "method": "projects/list", "result": []})
        assert server.get_operation_status(operation_id, base_id="connector")["result"] == []
    finally:
        authenticated_principal.reset(principal)
    principal = authenticated_principal.set("other")
    try:
        with pytest.raises(ToolError, match="Operation not found"):
            server.get_operation_status(operation_id, base_id="connector")
    finally:
        authenticated_principal.reset(principal)


@pytest.mark.parametrize("action", ["read", "write"])
def test_changed_relay_task_cannot_complete_after_mcp_restart(tmp_path, monkeypatch, action):
    config = ApiSettings(_env_file=None, transport="dcc", operation_db=str(tmp_path / "ops.sqlite"))
    target = Target(config, "connector", "restart-target")
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    operation, task = str(uuid4()), str(uuid4())
    route = "projects/list" if action == "read" else "projects/create"
    context = server._target.set(target)
    try:
        store = server.operation_store()
        if action == "write":
            plan = store.create_plan("create", {"name": "project"}, {}, 900)
            store.begin(plan.plan_id, operation, "create")
            store.mark_indeterminate(operation)
        store.remember_relay(operation, route, task)
    finally:
        server._target.reset(context)
    server._operation_store.cache_clear()
    monkeypatch.setattr(server.runtime, "call_target", lambda *args, **kwargs: pytest.fail("No resubmission allowed"))
    monkeypatch.setattr(server.runtime, "get_target_operation", lambda *args: {
        "operation_id": operation, "task_id": str(uuid4()), "method": route,
        "status": "completed", "result_ready": True, "http_status": 200, "result": {"ok": True}})
    with pytest.raises(ToolError, match="identity changed"):
        server.get_operation_status(operation, base_id="connector")
    if action == "write":
        context = server._target.set(target)
        try:
            assert server.operation_store().operation_status(operation)["status"] == "indeterminate"
        finally:
            server._target.reset(context)
