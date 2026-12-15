"""Profile-local discovery and single-action reads through the public Hermes plugin context."""

import json
from pathlib import Path

TEXT = {"type": "string", "minLength": 1}
TOOLS = {
    "executor_call": (
        "call",
        "Read one allowed action. Supply path and input directly. Copy the complete input object from the live signature, including any accountId. Never batch or replay.",
        "path",
        {
            "path": {**TEXT, "description": "Exact action path from executor_describe."},
            "input": {
                "type": "object",
                "additionalProperties": True,
                "description": "All action arguments as one JSON object, including nested fields.",
            },
        },
    ),
    "executor_find": (
        "search",
        "Search inside Executor for connected apps and actions. Set namespace to the app slug and query to action words. Prefer read_enabled matches for approved reads. Pass next unchanged to continue.",
        "query",
        {
            "query": TEXT,
            "namespace": {
                **TEXT,
                "description": "App slug. Set this whenever the user names a specific app.",
            },
            "offset": {"type": "integer", "minimum": 0},
            "limit": {"type": "integer", "minimum": 1},
        },
    ),
    "executor_describe": (
        "describe",
        "Describe one exact path from executor_find. Use its live signature before reading.",
        "path",
        {
            "path": TEXT,
            "namespace": {
                **TEXT,
                "description": "Expected app slug. Pass the same namespace used for search.",
            },
        },
    ),
    "executor_guidance": (
        "skills",
        "List guidance for an Executor app by slug. Supply a returned skill name to read it.",
        "app",
        {"app": TEXT, "name": TEXT},
    ),
}


def _arguments(args, required, fields):
    if not isinstance(args, dict) or set(args) - fields.keys():
        raise ValueError("Use only these fields: " + ", ".join(fields))
    if required not in args:
        raise ValueError(f"Missing required field: {required}")
    for field, value in args.items():
        spec = fields[field]
        if spec["type"] == "integer":
            if type(value) is not int or not spec["minimum"] <= value <= 9007199254740991:
                raise ValueError(f"{field} must be an integer >= {spec['minimum']}.")
        elif not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a nonempty string.")
    if required == "path":
        namespace = args.get("namespace")
        if namespace and not args["path"].startswith(f"tools.{namespace}."):
            raise ValueError(
                "Path does not match the requested app. Search again with its namespace."
            )
        return {"paths": [args["path"]]}
    return dict(args)


def _error(message):
    return json.dumps({"error": message})


def _failure(error):
    text = str(error).lower()
    if "timeout" in text or "timed out" in text:
        return _error("Executor timed out. No automatic retry was made by the plugin.")
    if any(term in text for term in ("401", "oauth", "unauthorized", "authentication")):
        return _error("Check this profile's Executor sign-in. Do not switch profiles.")
    if any(term in text for term in ("403", "denied", "forbidden", "declined")):
        return _error("Executor access denied. Stop and check this profile's permissions.")
    return _error("Executor request failed. Check the active profile's connection and inputs.")


def _read_enabled(ctx, path):
    allowed = ctx.get_config("read_paths", default=[])
    return (
        isinstance(allowed, list)
        and isinstance(path, str)
        and path.startswith("tools.")
        and "*" not in path
        and path in allowed
    )


def _read_args(ctx, args):
    if (
        not isinstance(args, dict)
        or set(args) != {"path", "input"}
        or not isinstance(args.get("input"), dict)
    ):
        raise ValueError(
            'Expected {"path":"tools.app.action","input":{...}}. Use the complete object from executor_describe.'
        )
    if not _read_enabled(ctx, args["path"]):
        raise ValueError(
            "This path is not enabled for reads in this profile. Stop and check the app and profile policy."
        )
    return {"calls": {"path": args["path"], "input": args["input"]}}


def _read_result(data):
    # Keep paused operations intact. Only the native resume flow may continue them.
    if data.get("status") != "completed":
        if data.get("status") in {
            "approval-required",
            "input-required",
            "pending",
            "paused",
        } or data.get("requestId"):
            return json.dumps(
                {
                    "pending": data,
                    "instruction": "Stop. Present the request to the user. Never repeat the call.",
                }
            )
        return _error(
            "Executor did not confirm completion. Check the original request. Do not replay."
        )
    outer = data.get("execution")
    inner = outer.get("value") if isinstance(outer, dict) and outer.get("ok") is True else None
    if not isinstance(inner, dict) or inner.get("ok") is not True or "value" not in inner:
        return _error(
            "Executor did not confirm a successful read. Inspect the signature and permissions. Do not replay."
        )
    return json.dumps(
        {"ok": True, "value": inner["value"], "unavailableApps": data.get("unavailableApps", [])},
        ensure_ascii=False,
    )


def _bind(ctx, operation, required, fields):
    def run(args, **kwargs):
        try:
            params = (
                _read_args(ctx, args) if operation == "call" else _arguments(args, required, fields)
            )
        except ValueError as exc:
            return json.dumps({"error": str(exc), "dispatched": False, "expected": list(fields)})
        try:
            reply = ctx.call_mcp("executor", operation, params)
        except PermissionError:
            return _error(
                "Plugin access to Executor is disabled. Check plugins.entries.executor.mcp_allowlist."
            )
        except TimeoutError:
            return _failure("timeout")
        except (OSError, RuntimeError, ValueError) as exc:
            return _failure(exc)
        if not isinstance(reply, dict) or reply.get("ok") is not True:
            return _failure(reply)
        if reply.get("truncated"):
            return _error("Incomplete Executor result. Narrow the query or use a smaller page.")
        data = reply.get("structuredContent", reply.get("result"))
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                if operation == "skills" and data.strip():
                    return json.dumps({"guidance": data})
        if not isinstance(data, dict):
            return _error("Unexpected Executor response. Check the native tool schema.")
        if operation == "call":
            return _read_result(data)
        if data.get("error") or data.get("ok") is False:
            return _failure(data)
        if operation == "describe":
            if not isinstance(data.get("items"), list):
                return _error("No exact signature. Check the path with executor_find.")
            matches = [
                item
                for item in data.get("items") or []
                if isinstance(item, dict) and item.get("path") == args["path"]
            ]
            if not matches or not matches[0].get("signature"):
                return _error("No exact signature. Use executor_find and copy a returned path.")
            data["read_enabled"] = _read_enabled(ctx, args["path"])
            if data["read_enabled"]:
                data["next_tool"] = "executor_call"
        if operation == "search":
            if not isinstance(data.get("items"), list):
                return _error("Missing Executor search results. Check the native schema.")
            enabled = []
            for item in data["items"]:
                if not isinstance(item, dict):
                    continue
                path = item.get("path")
                namespace = params.get("namespace")
                item["read_enabled"] = _read_enabled(ctx, path) and (
                    not namespace or path.startswith(f"tools.{namespace}.")
                )
                if item["read_enabled"] and path not in enabled:
                    enabled.append(path)
            data.pop("read_paths_on_page", None)
            data = {"read_paths_on_page": enabled, **data}
            if "namespace" not in params and data["items"]:
                data["hint"] = (
                    "These matches span the connected catalog. For a named app, search again "
                    "with its namespace before choosing any path. Other apps can expose the same action."
                )
            if data.get("unavailableApps"):
                data["warning"] = "Some apps are unavailable. Results may be incomplete."
            elif not data["items"]:
                data["hint"] = "No matches on this page. Try fewer words or omit namespace."
        return json.dumps(data, ensure_ascii=False)

    return run


def register(ctx):
    ctx.register_skill("routing", Path(__file__).parent / "skills/routing/SKILL.md")
    for name, (operation, description, required, fields) in TOOLS.items():
        schema = {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": fields,
                "required": ["path", "input"] if operation == "call" else [required],
                "additionalProperties": False,
            },
        }
        ctx.register_tool(
            name=name,
            toolset="executor_reads" if operation == "call" else "executor_discovery",
            schema=schema,
            handler=_bind(ctx, operation, required, fields),
        )
