"""Profile-local discovery through the public Hermes plugin context."""

import json
from pathlib import Path

TEXT = {"type": "string", "minLength": 1}
TOOLS = {
    "executor_find": (
        "search",
        "Search inside Executor for connected apps and actions. For a named app set namespace to its slug and query to action words. Pass next unchanged to continue.",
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
        "Get the exact live input and output signature for one action path returned by executor_find.",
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
    return _error("Executor discovery failed. Check the active profile's connection and inputs.")


def _bind(ctx, operation, required, fields):
    def run(args, **kwargs):
        try:
            params = _arguments(args, required, fields)
        except ValueError as exc:
            return _error(str(exc))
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
        if operation == "search":
            if not isinstance(data.get("items"), list):
                return _error("Missing Executor search results. Check the native schema.")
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
                "required": [required],
                "additionalProperties": False,
            },
        }
        ctx.register_tool(
            name=name,
            toolset="executor_discovery",
            schema=schema,
            handler=_bind(ctx, operation, required, fields),
        )
