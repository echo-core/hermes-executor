import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/routing/SKILL.md"
register = runpy.run_path(str(ROOT / "__init__.py"))["register"]


class Context:
    def __init__(self, result=None, mode="restricted"):
        self.mode = mode
        self.allowed = []
        self.tools = {}
        self.calls = []
        self.reply = {"ok": True, "result": result}
        register(self)

    def get_config(self, key, default=None):
        if key == "mode":
            return self.mode
        assert key == "read_paths"
        return self.allowed

    def register_tool(self, **tool):
        assert tool["name"] not in self.tools
        self.tools[tool["name"]] = tool

    def register_skill(self, name, path):
        assert (name, path) == ("routing", SKILL)
        self.skill = name

    def call_mcp(self, *args):
        self.calls.append(args)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def run(self, tool, **args):
        return json.loads(self.tools["executor_" + tool]["handler"](args, session_id="test"))


def test_registration_and_skill():
    ctx = Context()
    assert ctx.skill == "routing"
    assert set(ctx.tools) == {
        "executor_find",
        "executor_describe",
        "executor_guidance",
        "executor_call",
    }
    manifest = (ROOT / "plugin.yaml").read_text()
    for name, tool in ctx.tools.items():
        assert f"  - {name}" in manifest
        assert tool["toolset"] == (
            "executor_reads" if name == "executor_call" else "executor_discovery"
        )
        assert tool["schema"]["parameters"]["additionalProperties"] is False
    for file in ("pyproject.toml", "uv.lock", "mcp.json", "plugin.json"):
        assert not (ROOT / file).exists()
    body = SKILL.read_text()
    assert len(body.split()) <= 250
    example = json.loads(body.split("```json\n")[1].split("```")[0])
    (call,) = example["calls"]
    ctx.tools[call["name"]]["handler"](call["arguments"])
    assert ctx.calls == [("executor", "search", {"namespace": "example", "query": "list folders"})]


def test_search_and_pagination():
    page = {"query": "list", "namespace": "app", "offset": 2, "limit": 2}
    ctx = Context(json.dumps({"items": [], "next": page, "unavailableApps": ["app"]}))
    out = ctx.run("find", query="list")
    assert out["warning"] and out["next"] == page
    ctx.run("find", **out["next"])
    assert ctx.calls[-1] == ("executor", "search", page)
    assert Context({"items": []}).run("find", query="x")["hint"]


def test_description_and_isolation():
    a = Context("summary")
    b = Context({"missing": ["tools.test.read"]})
    path = "tools.test.read"
    item = {"path": path, "signature": "(input: {id: string}) => Result"}
    a.reply["structuredContent"] = {"items": [item]}
    assert a.run("describe", namespace="test", path=path)["items"] == [item]
    assert "error" in b.run("describe", namespace="test", path=path)
    assert "error" in a.run("describe", path="other")
    assert b.calls == [("executor", "describe", {"paths": [path]})]


def test_guidance():
    ctx = Context({"skills": ["help"]})
    assert ctx.run("guidance", app="app") == {"skills": ["help"]}
    ctx.reply["result"] = "Guide"
    assert ctx.run("guidance", app="app", name="help") == {"guidance": "Guide"}
    assert ctx.calls[-1] == ("executor", "skills", {"app": "app", "name": "help"})


@pytest.mark.parametrize(
    "tool,args",
    [
        ("find", {}),
        ("find", {"query": " "}),
        ("find", {"query": "x", "limit": False}),
        ("find", {"query": "x", "offset": -1}),
        ("find", {"query": "x", "operation": "call"}),
        ("describe", {"path": ["x"]}),
        ("guidance", {"app": "x", "server": "other"}),
    ],
)
def test_invalid_never_dispatches(tool, args):
    ctx = Context()
    assert ctx.run(tool, **args)["error"]
    assert not ctx.calls


@pytest.mark.parametrize(
    "reply",
    [
        PermissionError("private"),
        TimeoutError(),
        RuntimeError("private"),
        {"ok": False, "error": "401 private"},
        {"ok": True, "truncated": True, "result": "private"},
        {"ok": True, "result": {"error": "denied private"}},
        {"ok": True, "result": "private"},
    ],
)
def test_no_replay_or_raw_errors(reply):
    ctx = Context()
    ctx.reply = reply
    msg = ctx.run("find", query="read")["error"]
    assert "private" not in msg and len(ctx.calls) == 1


def test_same_action_different_app():
    path = "tools.first.read"
    ctx = Context({"items": [{"path": path, "signature": "read()"}]})
    assert "namespace" in ctx.run("find", query="read")["hint"]
    assert "error" in ctx.run("describe", path=path, namespace="second")
    assert len(ctx.calls) == 1
    assert ctx.run("describe", path=path, namespace="first")["items"][0]["path"] == path
    assert ctx.calls[-1] == ("executor", "describe", {"paths": [path]})


PATH = "tools.example.list"


def prepare(ctx):
    saved = ctx.reply
    ctx.reply = {"ok": True, "result": {"items": [{"path": PATH, "signature": "list()"}]}}
    field = "action_ref" if ctx.mode == "native" else "read_ref"
    ref = ctx.run("describe", namespace="example", path=PATH)[field]
    describe = ctx.reply
    original = ctx.call_mcp

    def invoke(server, op, params):
        ctx.reply = describe if op == "describe" else saved
        return original(server, op, params)

    ctx.call_mcp = invoke
    return {"namespace": "example", "path": PATH, field: ref, "input": {}}


def test_single_read_and_revocation():
    data = {"status": "completed", "execution": {"ok": True, "value": {"ok": True, "value": False}}}
    ctx = Context(data)
    second = Context(data)
    ctx.allowed = [PATH]
    args = {**prepare(ctx), "input": {"accountId": "ID", "input": {"query": {}}}}
    assert ctx.run("call", **args) == {"ok": True, "value": False, "unavailableApps": []}
    assert ctx.calls[-1] == ("executor", "call", {"calls": {"path": PATH, "input": args["input"]}})
    assert [c[1] for c in ctx.calls] == ["describe", "describe", "call"]
    assert not second.run("call", **args)["dispatched"]
    assert not second.calls
    ctx.allowed = []
    assert not ctx.run("call", **args)["dispatched"]
    assert len(ctx.calls) == 3


@pytest.mark.parametrize(
    "args",
    [
        {"path": PATH},
        {"input": {}},
        {"path": PATH, "input": "{}"},
        {"path": PATH, "input": []},
        {"path": PATH, "input": {}, "server": "other"},
        {"calls": [{"path": PATH, "input": {}}]},
        {"path": "tools.other.list", "input": {}},
        {"path": "tools.example.*", "input": {}},
    ],
)
def test_read_guards(args):
    ctx = Context()
    ctx.allowed = [PATH, "tools.example.*"]
    assert ctx.run("call", **args)["dispatched"] is False
    assert not ctx.calls


@pytest.mark.parametrize("status", ["approval-required", "input-required"])
def test_paused_call_is_not_replayed(status):
    payload = {"status": status, "requestId": "fixture"}
    ctx = Context(payload)
    ctx.allowed = [PATH]
    assert ctx.run("call", **prepare(ctx))["pending"] == payload
    assert len(ctx.calls) == 3


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"ok": False},
        {"ok": True, "value": {"ok": False}},
        {"ok": True, "value": {"ok": True}},
    ],
)
def test_unconfirmed_read(value):
    ctx = Context({"status": "completed", "execution": value})
    ctx.allowed = [PATH]
    assert "error" in ctx.run("call", **prepare(ctx))
    assert len(ctx.calls) == 3


def test_description_reports_profile_read_policy():
    ctx = Context({"items": [{"path": PATH, "signature": "()"}]})
    assert ctx.run("describe", namespace="example", path=PATH)["read_enabled"] is False
    ctx.allowed = [PATH]
    assert ctx.run("describe", namespace="example", path=PATH)["next_tool"] == "executor_call"


def test_search_marks_only_visible_same_app_reads():
    path = "tools.test.read"
    hidden = "tools.test.hidden"
    other = "tools.other.read"
    ctx = Context(
        {
            "items": [
                {"path": path},
                {"path": other},
                {"path": "tools.test.write", "read_enabled": True},
                {},
            ],
            "read_paths_on_page": [hidden],
            "remaining": 2,
        }
    )
    ctx.allowed = [path, hidden, other]
    result = ctx.run("find", query="read", namespace="test")
    assert result["read_paths_on_page"] == [path]
    assert [item["read_enabled"] for item in result["items"]] == [True, False, False, False]
    assert result["remaining"] == 2
    assert hidden not in json.dumps(result)
    ctx.allowed.clear()
    assert ctx.run("find", query="read")["read_paths_on_page"] == []


def test_search_policy_is_profile_local():
    page = {"items": [{"path": "tools.test.read"}]}
    a, b = Context(page), Context(page)
    a.allowed = ["tools.test.read"]
    assert a.run("find", query="read")["items"][0]["read_enabled"]
    assert not b.run("find", query="read")["items"][0]["read_enabled"]


@pytest.mark.parametrize(
    "override",
    [
        {"namespace": "other"},
        {"namespace": "example.list"},
        {"read_ref": "bad"},
        {"path": "tools.example.other"},
        {"input": []},
        {"read_ref": ""},
    ],
)
def test_bound_read(override):
    ctx = Context()
    ctx.allowed = [PATH, "tools.example.other"]
    args = prepare(ctx)
    assert ctx.run("call", **{**args, **override})["dispatched"] is False
    assert all(c[1] == "describe" for c in ctx.calls)


def test_changed_signature_and_other_registration():
    a, b = Context(), Context()
    a.allowed = b.allowed = [PATH]
    args = prepare(a)
    prepare(b)
    assert not b.run("call", **args)["dispatched"]
    a.reply["result"]["items"][0]["signature"] = "changed()"
    assert not a.run("call", **args)["dispatched"]
    assert all(c[1] == "describe" for c in a.calls + b.calls)


def test_read_filter_is_local_and_preserves_empty_page_cursor():
    page = {"query": "list", "namespace": "example", "offset": 10}
    ctx = Context(
        {
            "items": [{"path": "tools.example.delete", "read_enabled": True}, None],
            "remaining": 4,
            "next": page,
            "unavailableApps": ["other"],
        }
    )
    ctx.allowed = [PATH]
    out = ctx.run("find", query="list", namespace="example", reads_only=True)
    assert out["items"] == [] and out["remaining_unfiltered"] == 4 and "remaining" not in out
    assert out["warning"] and "next" in out["hint"]
    assert out["next"] == {**page, "reads_only": True}
    ctx.reply["result"] = {"items": [{"path": PATH}, {"path": "tools.other.list"}]}
    assert ctx.run("find", **out["next"])["items"] == [{"path": PATH, "read_enabled": True}]
    assert ctx.calls[-1] == ("executor", "search", page)
    assert "reads_only" not in ctx.calls[0][2]


@pytest.mark.parametrize("value", [1, 0, None, "true", []])
def test_bad_filter_never_dispatches(value):
    ctx = Context()
    assert ctx.run("find", query="list", reads_only=value)["dispatched"] is False
    assert not ctx.calls


def test_hints_and_read_sounding_names_do_not_grant_access():
    ctx = Context(
        {"items": [{"path": PATH, "annotations": {"readOnlyHint": True}, "signature": "list()"}]}
    )
    assert not ctx.run("find", query="list", reads_only=True)["items"]
    assert not ctx.run("describe", namespace="example", path=PATH)["read_enabled"]
    assert ctx.run("find", query="list")["items"][0]["path"] == PATH


@pytest.mark.parametrize("managed", [True, False])
def test_policy_scoped_flags(monkeypatch, managed):
    import sys
    from types import ModuleType, SimpleNamespace

    cfg = ModuleType("hermes_cli.config")
    managed_doc = {"mcp_servers": {"executor": {"url": "managed-url"}}} if managed else {}
    cfg.managed_scope = SimpleNamespace(load_managed_config=lambda *, strict: managed_doc)
    cfg.load_config_readonly = lambda: {
        "plugins": {"entries": {"executor": {"mcp_allowlist": ["executor"]}}},
        "mcp_servers": {"executor": {"url": "user-url"}},
    }
    backend = ModuleType("hermes_cli.config_backend")
    backend.get_config_backend = lambda: SimpleNamespace(honors_managed_config=lambda: True)
    monkeypatch.setitem(sys.modules, "hermes_cli.config", cfg)
    monkeypatch.setitem(sys.modules, "hermes_cli.config_backend", backend)

    class RpcContext(Context):
        def register_rpc(self, name, handler):
            assert name == "connection.policy"
            self.policy = handler

    ctx = RpcContext()
    ctx.allowed = [PATH, PATH, "tools.other.*"]
    assert ctx.policy({"profile": "other"}) == {
        "policy": "managed" if managed else "user",
        "granted": True,
        "read_count": 1,
        "mode": "restricted",
    }
    cfg.managed_scope.load_managed_config = lambda **kw: 1 / 0
    assert ctx.policy({}) == {"policy": "unknown"}


def test_native_without_list():
    ctx = Context(
        {
            "status": "completed",
            "execution": {"ok": True, "value": {"ok": True, "path": PATH, "value": 42}},
        },
        mode="native",
    )
    args = prepare(ctx)
    tool = ctx.tools["executor_call"]
    assert tool["toolset"] == "executor_actions"
    assert set(tool["schema"]["parameters"]["required"]) == set(args)
    assert "action_ref" in args and "read_ref" not in args
    assert ctx.run("call", **args, server="other")["dispatched"] is False
    assert ctx.run("call", **args)["value"] == 42
    assert [a[1] for a in ctx.calls] == ["describe", "describe", "call"]
    assert ctx.calls[-1] == ("executor", "call", {"calls": {"path": PATH, "input": {}}})
    ctx.mode = "restricted"
    assert ctx.run("call", **args)["dispatched"] is False
    assert len(ctx.calls) == 3


@pytest.mark.parametrize("mode", ["discovery", "unknown", None, []])
def test_no_action_helper(mode):
    ctx = Context(
        {
            "items": [{"path": PATH, "signature": "list()"}],
            "action_ref": "fake",
            "read_ref": "fake",
            "call_enabled": True,
        },
        mode=mode,
    )
    ctx.allowed = [PATH]
    assert "executor_call" not in ctx.tools
    out = ctx.run("describe", namespace="example", path=PATH)
    assert not out["call_enabled"] and not out["read_enabled"]
    assert "read_ref" not in out and "action_ref" not in out


def test_native_cannot_claim_reviewed_reads():
    ctx = Context({"items": [{"path": PATH, "signature": "list()"}]}, mode="native")
    ctx.allowed = [PATH]
    assert not ctx.run("find", query="list", reads_only=True)["items"]
    out = ctx.run("describe", namespace="example", path=PATH)
    assert out["call_enabled"] and not out["read_enabled"] and "read_ref" not in out


def test_changed_mode_during_recheck():
    ctx = Context(mode="native")
    args = prepare(ctx)
    original = ctx.call_mcp

    def change(*params):
        ctx.mode = "discovery"
        return original(*params)

    ctx.call_mcp = change
    assert ctx.run("call", **args)["dispatched"] is False
    assert [a[1] for a in ctx.calls] == ["describe", "describe"]


@pytest.mark.parametrize(
    "status", ["approval-required", "input-required", "busy", "unavailable", "capacity-exceeded"]
)
def test_native_stop(status):
    data = {
        "status": status,
        "requestId": "original",
        "elicitation": {"url": "https://example.org/approve"},
    }
    ctx = Context(data, mode="native")
    out = ctx.run("call", **prepare(ctx))
    assert out["retryable"] is False
    if status.endswith("-required"):
        assert out["pending"] == data
    else:
        assert "pending" not in out and "error" in out
    assert [a[1] for a in ctx.calls] == ["describe", "describe", "call"]
