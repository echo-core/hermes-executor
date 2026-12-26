import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/routing/SKILL.md"
register = runpy.run_path(str(ROOT / "__init__.py"))["register"]


class Context:
    def __init__(self, result=None):
        self.tools = {}
        self.calls = []
        self.reply = {"ok": True, "result": result}
        register(self)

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
            "executor_actions" if name == "executor_call" else "executor_discovery"
        )
        assert tool["schema"]["parameters"]["additionalProperties"] is False
    for file in ("pyproject.toml", "uv.lock", "mcp.json", "plugin.json"):
        assert not (ROOT / file).exists()
    body = SKILL.read_text()
    assert len(body.split()) <= 340
    example = json.loads(body.split("```json\n")[1].split("```")[0])
    (call,) = example["calls"]
    ctx.tools[call["name"]]["handler"](call["arguments"])
    assert ctx.calls == [("executor", "search", {"namespace": "example", "query": "list folders"})]


def test_upload_verification_skill_preserves_write_outcome():
    body = " ".join(SKILL.read_text().split())
    assert "Keep each accepted upload result." in body
    assert "live schema to find an authorized read for the returned object" in body
    assert "complete bytes with the original payload, directly or by checksum" in body
    assert "Metadata and partial bytes are insufficient." in body
    assert "report verified success and stop for that item" in body
    assert "Upload accepted. Verification incomplete." in body
    assert "Never replay the upload or try another write" in body
    assert "For pending uploads, wait for successful resume before readback." in body
    assert not any(term in body.lower() for term in ("onedrive", "drive-id", "driveitem"))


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


def prepare(ctx, signature="list()"):
    saved = ctx.reply
    ctx.reply = {"ok": True, "result": {"items": [{"path": PATH, "signature": signature}]}}
    field = "action_ref"
    ref = ctx.run("describe", namespace="example", path=PATH)[field]
    describe = ctx.reply
    original = ctx.call_mcp

    def invoke(server, op, params):
        ctx.reply = describe if op == "describe" else saved
        return original(server, op, params)

    ctx.call_mcp = invoke
    return {"namespace": "example", "path": PATH, field: ref, "input": {}}


def test_single_action_and_isolation():
    data = {"status": "completed", "execution": {"ok": True, "value": {"ok": True, "value": False}}}
    ctx = Context(data)
    second = Context(data)
    args = {**prepare(ctx), "input": {"accountId": "ID", "input": {"query": {}}}}
    assert ctx.run("call", **args) == {"ok": True, "value": False, "unavailableApps": []}
    assert ctx.calls[-1] == ("executor", "call", {"calls": {"path": PATH, "input": args["input"]}})
    assert [c[1] for c in ctx.calls] == ["describe", "describe", "call"]
    assert not second.run("call", **args)["dispatched"]


@pytest.mark.parametrize(
    ("app", "reference", "readback"),
    [
        ("onedrive", {"driveId": "drive-1", "itemId": "file-1"}, {"base64": "c2FtcGxl"}),
        ("storage", {"key": "folder/file"}, {"base64": "c2FtcGxl"}),
        ("storage", {"key": "folder/file"}, {"base64": "b3RoZXI="}),
        ("storage", {"key": "folder/file"}, {"size": 6}),
        ("storage", {"key": "folder/file"}, None),
    ],
    ids=["drive-item", "object-key", "mismatch", "metadata-only", "failed-read"],
)
def test_upload_and_readback_keep_distinct_results(app, reference, readback):
    ctx = Context()
    upload = f"tools.{app}.upload"
    read = f"tools.{app}.readContent"
    dispatched = []

    def invoke(server, operation, params):
        assert server == "executor"
        if operation == "describe":
            (path,) = params["paths"]
            fields = ("base64",) if path == upload else tuple(reference)
            inputs = ", ".join(f"{field}: string" for field in fields)
            signature = f"(input: {{ accountId: string, input: {{ {inputs} }} }}) => Result"
            return {"ok": True, "result": {"items": [{"path": path, "signature": signature}]}}
        assert operation == "call"
        request = params["calls"]
        dispatched.append(request)
        if request["path"] == read and readback is None:
            raise TimeoutError
        value = reference if request["path"] == upload else readback
        return {
            "ok": True,
            "result": {
                "status": "completed",
                "execution": {"ok": True, "value": {"ok": True, "value": value}},
            },
        }

    def call(path, args):
        action_ref = ctx.run("describe", namespace=app, path=path)["action_ref"]
        return ctx.run(
            "call",
            namespace=app,
            path=path,
            action_ref=action_ref,
            input={"accountId": "fixture", "input": args},
        )

    ctx.call_mcp = invoke
    original = {"base64": "c2FtcGxl"}
    accepted = call(upload, original)
    assert accepted["ok"] and accepted["value"] == reference
    result = call(read, accepted["value"])
    if readback is None:
        assert result["retryable"] is False
        assert "error" in result
    else:
        assert result["ok"] and result["value"] == readback
    assert accepted["ok"] and accepted["value"] == reference
    assert dispatched == [
        {"path": upload, "input": {"accountId": "fixture", "input": original}},
        {"path": read, "input": {"accountId": "fixture", "input": reference}},
    ]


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
    assert ctx.run("call", **args)["dispatched"] is False
    assert not ctx.calls


@pytest.mark.parametrize("status", ["approval-required", "input-required"])
def test_paused_call_is_not_replayed(status):
    payload = {"status": status, "requestId": "fixture"}
    ctx = Context(payload)
    args = prepare(ctx)
    result = ctx.run("call", **args)
    assert result["pending"] == payload
    assert "native resume with the original requestId in this session" in result["instruction"]
    assert ctx.run("call", **args)["dispatched"] is False
    assert [op for _, op, _ in ctx.calls].count("call") == 1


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
    assert "error" in ctx.run("call", **prepare(ctx))
    assert len(ctx.calls) == 3


@pytest.mark.parametrize(
    "override",
    [
        {"namespace": "other"},
        {"namespace": "example.list"},
        {"action_ref": "bad"},
        {"path": "tools.example.other"},
        {"input": []},
        {"action_ref": ""},
    ],
)
def test_bound_read(override):
    ctx = Context()
    args = prepare(ctx)
    assert ctx.run("call", **{**args, **override})["dispatched"] is False
    assert all(c[1] == "describe" for c in ctx.calls)


def test_changed_signature_and_other_registration():
    a, b = Context(), Context()
    args = prepare(a)
    prepare(b)
    assert not b.run("call", **args)["dispatched"]
    a.reply["result"]["items"][0]["signature"] = "changed()"
    assert not a.run("call", **args)["dispatched"]
    assert all(c[1] == "describe" for c in a.calls + b.calls)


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
    assert ctx.policy({"profile": "other"}) == {
        "policy": "managed" if managed else "user",
        "granted": True,
    }
    cfg.managed_scope.load_managed_config = lambda **kw: 1 / 0
    assert ctx.policy({}) == {"policy": "unknown"}


def test_native_without_list():
    ctx = Context(
        {
            "status": "completed",
            "execution": {"ok": True, "value": {"ok": True, "path": PATH, "value": 42}},
        },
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


@pytest.mark.parametrize(
    "status", ["approval-required", "input-required", "busy", "unavailable", "capacity-exceeded"]
)
def test_native_stop(status):
    data = {
        "status": status,
        "requestId": "original",
        "elicitation": {"url": "https://example.org/approve"},
    }
    ctx = Context(data)
    out = ctx.run("call", **prepare(ctx))
    assert out["retryable"] is False
    if status.endswith("-required"):
        assert out["pending"] == data
    else:
        assert "pending" not in out and "error" in out
    assert [a[1] for a in ctx.calls] == ["describe", "describe", "call"]


def test_executor_is_the_only_catalog():
    manifest = (ROOT / "plugin.yaml").read_text()
    assert "config_schema:" not in manifest
    ctx = Context({"items": [], "next": {"query": "sync", "offset": 1}})
    assert "reads_only" not in ctx.tools["executor_find"]["schema"]["parameters"]["properties"]
    page = ctx.run("find", query="sync")
    assert page["next"] == {"query": "sync", "offset": 1}
    item = {"path": "tools.fresh.sync", "description": "new"}
    ctx.reply["result"] = {"items": [item]}
    assert ctx.run("find", **page["next"])["items"] == [item]
    ctx.reply["result"] = {"items": [{**item, "signature": "sync()"}]}
    out = ctx.run("describe", namespace="fresh", path=item["path"])
    assert out["action_ref"] and out["next_tool"] == "executor_call"
    assert set(out) == {"items", "action_ref", "next_tool"}


@pytest.mark.parametrize(
    "path", ["tools.example.*", "tools.example.", "tools.example..run", "tools.other.run"]
)
def test_requires_exact_path(path):
    ctx = Context()
    assert ctx.run("describe", namespace="example", path=path)["error"]
    assert not ctx.calls


@pytest.mark.parametrize(
    "reply",
    [
        {"ok": False, "error": "403 private"},
        {"ok": True, "result": {"items": []}},
        PermissionError("private"),
    ],
)
def test_server_revokes_before_dispatch(reply):
    ctx = Context()
    args = prepare(ctx)
    ctx.reply.clear()
    if isinstance(reply, dict):
        ctx.reply.update(reply)
    else:

        def deny(*params):
            ctx.calls.append(params)
            raise reply

        ctx.call_mcp = deny
    out = ctx.run("call", **args)
    assert out["dispatched"] is False and "private" not in out["error"]
    assert [a[1] for a in ctx.calls] == ["describe", "describe"]


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError(),
        {"ok": False, "error": "denied private"},
        {"ok": True, "truncated": True},
        {"ok": True, "result": {"status": "approval-required"}},
    ],
)
def test_uncertain_call_stops(reply):
    ctx = Context()
    ctx.reply = reply
    out = ctx.run("call", **prepare(ctx))
    assert not out["retryable"] and "private" not in out["error"]
    assert [a[1] for a in ctx.calls] == ["describe", "describe", "call"]


ROUTE = '{ accountId: "A", input: { path: { "parent-id": string, child?: number }, query?: { $top?: number, offset?: number } } }'
ITEM = "{ input: { path: { parent: string, child: string }, query?: { $select?: Array<string> } } }"


def test_shape_hints_are_live_and_preserve_ranking_and_cursor():
    items = [{"path": PATH, "input": s} for s in (ITEM, ROUTE, "unknown")]
    cursor = {"query": "list", "offset": 3}
    out = Context({"items": items, "next": cursor}).run("find", query="list")
    assert out["next"] == cursor
    assert [x["input"] for x in out["items"]] == [ITEM, ROUTE, "unknown"]
    a, b, c = out["items"]
    assert a["required_path"] == ["parent", "child"] and "paging" not in a
    assert b["required_path"] == ["parent-id"] and b["paging"] == ["$top", "offset"]
    assert "required_path" not in c and "paging" not in c


def test_missing_route_or_unsupported_limit_does_not_dispatch():
    ctx = Context()
    args = prepare(ctx, "(input: " + ITEM + ") => Promise<{value: string}>")
    for route in [
        {"path": {"parent": "id"}},
        {"path": {"parent": "id", "child": "other"}, "query": {"$top": 1}},
    ]:
        args["input"] = {"input": route}
        assert ctx.run("call", **args)["dispatched"] is False
    assert all(op == "describe" for _, op, _ in ctx.calls)


@pytest.mark.parametrize(
    "signature",
    [
        ROUTE,
        ROUTE.replace("number", "/** @integer */ number"),
        "unknown",
        ITEM + " | " + ROUTE,
        ITEM.replace("child: string", "child: Map<K,V>").replace(
            "$select?: Array<string>", "[key: string]: unknown"
        ),
    ],
)
def test_supported_or_unknown_shapes_reach_server(signature):
    ctx = Context()
    args = prepare(ctx, "(input: " + signature + ") => Result")
    args["input"] = {"accountId": "A", "input": {"path": {"parent-id": "p"}, "query": {"$top": 1}}}
    ctx.run("call", **args)
    assert ctx.calls[-1][1] == "call"


class HookContext(Context):
    def register_hook(self, name, handler):
        assert name == "on_session_end"
        self.end = handler


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError(),
        {"ok": True, "result": {"status": "approval-required", "requestId": "req"}},
        {"ok": False},
        {"ok": True, "truncated": True},
    ],
)
def test_guard_blocks_changed_inputs_until_turn_end_and_isolates_sessions(reply):
    ctx = HookContext()
    ctx.reply = reply
    args = prepare(ctx)
    assert not ctx.run("call", **args)["retryable"]
    args["input"] = {"changed": True}
    blocked = ctx.run("call", **args)
    assert not blocked["dispatched"] and not blocked["retryable"]
    ctx.tools["executor_call"]["handler"](args, session_id="other")
    ctx.end(session_id="other", completed=False)
    assert not ctx.run("call", **args)["dispatched"]
    ctx.end(session_id="test", completed=True)
    ctx.run("call", **args)
    assert [op for _, op, _ in ctx.calls].count("call") == 3


def test_inflight_blocks_duplicates_but_success_releases_path():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    entered, release = Event(), Event()
    ctx = Context(
        {"status": "completed", "execution": {"ok": True, "value": {"ok": True, "value": []}}}
    )
    args = prepare(ctx)
    original = ctx.call_mcp

    def pause(server, op, params):
        if op == "call":
            entered.set()
            assert release.wait(4)
        return original(server, op, params)

    ctx.call_mcp = pause
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(ctx.run, "call", **args)
        try:
            assert entered.wait(2)
            assert not ctx.run("call", **args)["dispatched"]
        finally:
            release.set()
        assert first.result()["ok"]
    assert ctx.run("call", **args)["ok"]


@pytest.mark.parametrize(
    "bad",
    [
        {"accountId": "A", "query": {"limit": 1}},
        {"query": {"limit": 1}},
        {"input": {"query": {"limit": 1}}},
        {"accountId": "A", "input": []},
    ],
)
def test_wrapped_action_rejects_missing_layers_before_dispatch_then_accepts_correction(bad):
    data = {"status": "completed", "execution": {"ok": True, "value": {"ok": True, "value": True}}}
    ctx = Context(data)
    args = prepare(ctx, '(input: { accountId: "A", input: { query?: { limit?: number } } }) => R')
    args["input"] = bad
    out = ctx.run("call", **args)
    assert not out["dispatched"] and "nesting" in out["error"]
    args["input"] = {"accountId": "A", "input": {"query": {"limit": 1}}}
    assert ctx.run("call", **args)["ok"]
    assert [x[1] for x in ctx.calls].count("call") == 1


@pytest.mark.parametrize(
    "sig",
    [
        "{accountId: string, input?: {}}",
        "{accountId: string, query: {}}",
        "{accountId: string, input: {}} | {query: {}}",
    ],
)
def test_optional_or_flat_actions_keep_their_own_shape(sig):
    ctx = Context()
    args = prepare(ctx, sig)
    args["input"] = {"accountId": "A", "query": {}}
    ctx.run("call", **args)
    assert ctx.calls[-1][1] == "call"


def test_account_type_comes_from_server():
    ctx = Context()
    args = prepare(ctx, "(input: { accountId: number, input: {} }) => R")
    args["input"] = {"accountId": 0, "input": {}}
    ctx.run("call", **args)
    assert ctx.calls[-1][1] == "call"


def test_return_union_does_not_mask_account_nesting_or_add_paging():
    sig = "(input: {accountId: string, input: {}}): Promise<{x: {} | null, query: {limit: number}}>"
    ctx = Context({"items": [{"path": PATH, "signature": sig}]})
    out = ctx.run("describe", namespace="example", path=PATH)
    assert "input_layout" in out and "paging" not in out


def test_quoted_namespace_preserves_exact_path_and_reference():
    path = 'tools["example-app"].list_items'
    ctx = Context({"items": [{"path": path, "signature": "list()"}]})
    args = {"path": path, "namespace": "example-app"}
    desc = ctx.run("describe", **args)
    assert ctx.calls[-1] == ("executor", "describe", {"paths": [path]})
    original = ctx.call_mcp

    def dispatch(server, op, params):
        if op == "call":
            ctx.reply = {
                "ok": True,
                "result": {
                    "status": "completed",
                    "execution": {"ok": True, "value": {"path": path, "ok": True, "value": []}},
                },
            }
        return original(server, op, params)

    ctx.call_mcp = dispatch
    result = ctx.run("call", **args, action_ref=desc["action_ref"], input={})
    assert result["ok"]
    assert ctx.calls[-1] == ("executor", "call", {"calls": {"path": path, "input": {}}})


@pytest.mark.parametrize(
    "path",
    [
        'tools["example-app"].list',
        'tools["example"].',
        'tools["example"].*',
        'tools["example"]extra.list',
        'tools["example"].nested..get',
    ],
)
def test_quoted_namespace_requires_exact_app_and_action(path):
    ctx = Context()
    assert ctx.run("describe", namespace="example", path=path)["error"]
    assert not ctx.calls


@pytest.mark.parametrize(
    "path",
    [
        'tools.example["list-items"]',
        'tools["example"]["$group"]["item-key"]',
        r'tools["ex\u0061mple"].router["get-item"]',
        'tools.example["%constructor"]',
    ],
)
def test_mixed_path_members(path):
    ctx = Context({"items": [{"path": path, "signature": "()"}]})
    assert ctx.run("describe", namespace="example", path=path)["action_ref"]
    assert ctx.calls[0][2] == {"paths": [path]}


@pytest.mark.parametrize(
    "path",
    [
        'tools.example["x"',
        "tools.example[0]",
        'tools.example["*"]',
        'tools.example["x"]suffix',
        'tools["example"]',
        'tools["example.other"].get',
        'tools.example["x"].',
    ],
)
def test_malformed_members_never_reach_mcp(path):
    ctx = Context()
    assert ctx.run("describe", namespace="example", path=path)["error"]
    assert not ctx.calls
