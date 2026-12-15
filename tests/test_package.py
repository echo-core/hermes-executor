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
    assert set(ctx.tools) == {"executor_find", "executor_describe", "executor_guidance"}
    manifest = (ROOT / "plugin.yaml").read_text()
    for name, tool in ctx.tools.items():
        assert f"  - {name}" in manifest
        assert tool["toolset"] == "executor_discovery"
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
    assert a.run("describe", path=path)["items"] == [item]
    assert "error" in b.run("describe", path=path)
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
