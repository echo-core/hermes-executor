"""Profile-local discovery and single actions through the public Hermes plugin context."""

import hmac
import json
import secrets
from pathlib import Path

TEXT = {"type": "string", "minLength": 1}
TOOLS = {
    "executor_call": (
        "call",
        "Run one user-authorized action. Writes may execute immediately. Copy namespace, path and action_ref from executor_describe. Supply the full input including any required accountId. Never replay a paused or uncertain call.",
        "path",
        {
            "namespace": {**TEXT, "description": "Requested app slug."},
            "action_ref": {
                **TEXT,
                "description": "Copy from executor_describe for this exact action.",
            },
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
        "Search inside Executor for connected apps and actions. Set namespace to the app slug and query to action words. Pass next unchanged to continue.",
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
        "Describe one exact path from executor_find. Use its live signature and returned next_tool. A matching signature never grants user consent.",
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
        if not _matches(namespace, args["path"]):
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


def _matches(namespace, path):
    return (
        isinstance(namespace, str)
        and bool(namespace.strip())
        and "." not in namespace
        and isinstance(path, str)
        and path.startswith(f"tools.{namespace}.")
        and "*" not in path
        and all(part.strip() for part in path.split("."))
    )


def _call_args(args):
    if (
        not isinstance(args, dict)
        or set(args) != {"namespace", "path", "action_ref", "input"}
        or not isinstance(args.get("action_ref"), str)
        or not args["action_ref"].isascii()
        or not isinstance(args.get("input"), dict)
    ):
        raise ValueError(
            "Use namespace, path, action_ref from executor_describe and the complete input object."
        )
    if not _matches(args["namespace"], args["path"]):
        raise ValueError("Use the requested app namespace and its exact action path.")
    return {"calls": {"path": args["path"], "input": args["input"]}}


def _uncertain(reason):
    return json.dumps(
        {"error": reason + " Check the original operation. Do not replay.", "retryable": False}
    )


def _action_result(data, path):
    status = data.get("status")
    if (
        status in ("approval-required", "input-required", "pending", "paused")
        and isinstance(data.get("requestId"), str)
        and data["requestId"].strip()
    ):
        return json.dumps(
            {
                "pending": data,
                "retryable": False,
                "instruction": "Stop. Show the operation and request to the user. Wait for their decision. Use native resume with the original requestId in this session. Follow its live schema. Never repeat the call.",
            }
        )
    if status == "busy":
        return _uncertain("A resume is in progress. Wait for its result.")
    if status == "unavailable":
        return _uncertain("The original request is unavailable. Inspect its status.")
    if status != "completed" or data.get("error") or data.get("ok") is False:
        return _uncertain("Executor did not confirm completion.")
    outer = data.get("execution")
    inner = outer.get("value") if isinstance(outer, dict) and outer.get("ok") is True else None
    if (
        not isinstance(inner, dict)
        or inner.get("ok") is not True
        or "value" not in inner
        or inner.get("path", path) != path
        or inner.get("error")
        or outer.get("error")
    ):
        return _uncertain("Executor did not confirm a successful action.")
    return json.dumps(
        {"ok": True, "value": inner["value"], "unavailableApps": data.get("unavailableApps", [])},
        ensure_ascii=False,
    )


def _bind(ctx, operation, required, fields, key):
    def describe(args):
        fields = TOOLS["executor_describe"][3]
        return json.loads(
            _bind(ctx, "describe", "path", fields, key)(
                {"namespace": args["namespace"], "path": args["path"]}
            )
        )

    def run(args, **kwargs):
        try:
            params = _call_args(args) if operation == "call" else _arguments(args, required, fields)
            if operation == "call":
                live = describe(args)
                if not live.get("action_ref") or not hmac.compare_digest(
                    args["action_ref"], live.get("action_ref", "")
                ):
                    raise ValueError(
                        live.get("error")
                        or "Signature or access changed. Run executor_describe again before calling."
                    )
        except ValueError as exc:
            return json.dumps({"error": str(exc), "dispatched": False, "expected": list(fields)})
        try:
            reply = ctx.call_mcp("executor", operation, params)
        except PermissionError:
            return _error(
                "Plugin access to Executor is disabled. Check plugins.entries.executor.mcp_allowlist."
            )
        except (TimeoutError, OSError, RuntimeError, ValueError) as exc:
            if operation == "call":
                return _uncertain("Executor transport failed. The action may have run.")
            return _failure(exc)
        if operation == "call" and (
            not isinstance(reply, dict) or reply.get("ok") is not True or reply.get("truncated")
        ):
            return _uncertain("Incomplete Executor response. The action may have run.")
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
            if operation == "call":
                return _uncertain("Invalid Executor response.")
            return _error("Unexpected Executor response. Check the native tool schema.")
        if operation == "call":
            return _action_result(data, args["path"])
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
            if (
                len(matches) != 1
                or not isinstance(matches[0].get("signature"), str)
                or not matches[0]["signature"].strip()
            ):
                return _error("No exact signature. Use executor_find and copy a returned path.")
            payload = json.dumps(
                [args["namespace"], args["path"], matches[0]["signature"]]
            ).encode()
            ref = hmac.digest(key, payload, "sha256").hex()[:16]
            data = {**data, "items": matches, "action_ref": ref, "next_tool": "executor_call"}
        if operation == "search":
            if not isinstance(data.get("items"), list):
                return _error("Missing Executor search results. Check the native schema.")
            data = dict(data)
            data.pop("action_ref", None)
            data.pop("next_tool", None)
            data["items"] = [
                {k: v for k, v in item.items() if k not in ("action_ref", "next_tool")}
                if isinstance(item, dict)
                else item
                for item in data["items"]
            ]
            if "namespace" not in params and data["items"]:
                data["hint"] = (
                    "These matches span the connected catalog. For a named app, search again "
                    "with its namespace before choosing any path. Other apps can expose the same action."
                )
            if data.get("unavailableApps"):
                data["warning"] = "Some apps are unavailable. Results may be incomplete."
            if not data["items"] and not data.get("unavailableApps"):
                data["hint"] = (
                    "Follow next." if data.get("next") else "Try fewer words in the same app."
                )
        return json.dumps(data, ensure_ascii=False)

    return run


def _connection_policy():
    # Only disclose policy. All server and OAuth writes go through native Hermes controls.
    from hermes_cli.config import load_config_readonly, managed_scope
    from hermes_cli.config_backend import get_config_backend

    if not get_config_backend().honors_managed_config():
        return {"policy": "unknown"}
    managed = managed_scope.load_managed_config(strict=True)
    if not isinstance(managed, dict):
        return {"policy": "unknown"}
    pinned = managed.get("mcp_servers", {}).get("executor", {})
    cfg = load_config_readonly()
    entry = cfg.get("plugins", {}).get("entries", {}).get("executor", {})
    grant = entry.get("mcp_allowlist", [])
    return {
        "policy": "managed" if "url" in pinned else "user",
        "granted": isinstance(grant, list) and "executor" in grant,
    }


def _policy_rpc():
    def policy(params, **kwargs):
        try:
            return _connection_policy()
        except Exception:
            # Never forward config errors or their contents through plugin RPC.
            return {"policy": "unknown"}

    return policy


def register(ctx):
    if hasattr(ctx, "register_rpc"):
        ctx.register_rpc("connection.policy", _policy_rpc())
    key = secrets.token_bytes(32)
    ctx.register_skill("routing", Path(__file__).parent / "skills/routing/SKILL.md")
    for name, (operation, description, required, fields) in TOOLS.items():
        toolset = "executor_actions" if operation == "call" else "executor_discovery"
        schema = {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": fields,
                "required": list(fields) if operation in {"describe", "call"} else [required],
                "additionalProperties": False,
            },
        }
        ctx.register_tool(
            name=name,
            toolset=toolset,
            schema=schema,
            handler=_bind(ctx, operation, required, fields, key),
        )
