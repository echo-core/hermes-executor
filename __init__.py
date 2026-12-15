"""Profile-local discovery and single actions through the public Hermes plugin context."""

import hmac
import json
import re
import secrets
import threading
from pathlib import Path

TEXT = {"type": "string", "minLength": 1}
TOOLS = {
    "executor_call": (
        "call",
        "Run one user-authorized action. Writes may execute immediately. Copy namespace, path and action_ref from executor_describe. For account-wrapped actions, use input.accountId and input.input for the action fields. Never replay a paused or uncertain call.",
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
        "Search inside Executor for connected apps and actions. Keep namespace fixed to the requested app. Include list for collections or get for one known item. Compare required_path and paging before choosing. Pass next unchanged to continue.",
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
        "Describe one exact path from executor_find. Use its live signature and returned next_tool. If the required path needs an unknown item ID, look for a list action. A signature never grants consent.",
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


_DOT_MEMBER = re.compile(r"\.([A-Za-z0-9_$][A-Za-z0-9_$-]*)")


def _matches(namespace, path):
    # Executor expressions can mix dot and JSON-quoted bracket members.
    # Compare the first member only. Never rewrite the discovered path.
    if not isinstance(namespace, str) or not namespace.strip() or "." in namespace:
        return False
    if not isinstance(path, str) or not path.startswith("tools"):
        return False
    pos = 5
    count = 0
    while pos < len(path):
        if match := _DOT_MEMBER.match(path, pos):
            member = match[1]
            pos = match.end()
        elif path.startswith('["', pos):
            try:
                member, end = json.JSONDecoder().raw_decode(path, pos + 1)
            except ValueError:
                return False
            if not path.startswith("]", end) or not member.strip() or "*" in member:
                return False
            pos = end + 1
        else:
            return False
        if not count and member != namespace:
            return False
        count += 1
    return count >= 2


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


# Recognize only the simple route object in Executor's generated input type.
# A nested type, union of input shapes or unfamiliar syntax stays server-validated.
_WRAPPED = re.compile(
    r"^\s*(?:\(\s*input\s*:\s*)?\{\s*accountId\s*:\s*[^{};,]{1,2048}?,\s*input\s*:\s*\{"
)
_ROUTE = re.compile(
    r"^\s*(?:\(\s*input\s*:\s*)?\{\s*(?:accountId\s*:\s*[^{};,]{1,2048}?,\s*)?"
    r"input\s*:\s*\{\s*path\s*:\s*\{([^{}]{1,2048})\}\s*,?\s*"
)
_FIELD = re.compile(r'\s*("[\w$.-]+"|[\w$]+)(\??)\s*:\s*(?:string|number|boolean)\s*')
_PAGE_KEYS = {
    "$top",
    "$skip",
    "top",
    "skip",
    "limit",
    "offset",
    "page",
    "pageSize",
    "per_page",
    "cursor",
}
_QUERY_FIELD = re.compile(
    r'\s*("[\w$.-]+"|[\w$]+)\??\s*:\s*(?:string|number|boolean|Array<(?:string|number)>)\s*'
)


def _shape(raw, query_args=None):
    if not isinstance(raw, str):
        return {}
    text = re.sub(
        r"/\*.*?\*/", "", re.split(r"=>|\)\s*:\s*Promise\s*<", raw, maxsplit=1)[0], flags=re.S
    )
    if re.search(r"\}\s*\|", text):
        return {}
    out = {}
    if _WRAPPED.match(text):
        out["input_layout"] = (
            "Use input.accountId and input.input. Put action fields inside input.input."
        )
    match = _ROUTE.match(text)
    if match:
        fields = [_FIELD.fullmatch(x) for x in match[1].strip().rstrip(",").split(",")]
        if all(fields):
            required = [f[1].strip('"') for f in fields if not f[2]]
            if required:
                out["required_path"] = required
    query = re.search(r"\bquery\??\s*:\s*\{([^{}]*)\}", text)
    if query:
        names = re.findall(r'(?:^|,)\s*"?([\w$.-]+)"?\??\s*:', query[1])
        paging = [name for name in names if name in _PAGE_KEYS]
        if paging:
            out["paging"] = paging
        # Only reject unsupported paging in a simple, closed route query.
        if (
            isinstance(query_args, dict)
            and match
            and match.end() == query.start()
            and text[query.end() :].lstrip().startswith((",", "}"))
            and all(_QUERY_FIELD.fullmatch(x) for x in query[1].strip().rstrip(",").split(","))
        ):
            missing = (_PAGE_KEYS & query_args.keys()) - set(names)
            if missing:
                raise ValueError(
                    "This signature lacks "
                    + ", ".join(sorted(missing))
                    + ". Find a collection action supporting the requested limit. Do not remove the limit."
                )
    return out


def _candidate(item):
    if not isinstance(item, dict):
        return item
    clean = {
        k: v
        for k, v in item.items()
        if k not in ("action_ref", "next_tool", "required_path", "paging", "input_layout")
    }
    hints = _shape(item.get("input"))
    hints.pop("input_layout", None)
    return {**hints, **clean}


class _TurnGuard:
    """Reserve an action while in flight. Keep uncertain outcomes until turn end."""

    def __init__(self):
        self.lock = threading.Lock()
        self.active = set()
        self.stopped = {}

    def end(self, session_id=None, **kwargs):
        with self.lock:
            self.stopped.pop(session_id, None)

    def dispatch(self, session, path, send):
        if not session:
            return send()
        slot = (session, path)
        with self.lock:
            if slot in self.active or path in self.stopped.get(session, ()):
                return json.dumps(
                    {
                        "error": "This action is in progress, pending or unconfirmed. Stop and check the original request. Do not replay.",
                        "retryable": False,
                        "dispatched": False,
                    }
                )
            self.active.add(slot)
        stop = True
        try:
            result = send()
            stop = json.loads(result).get("ok") is not True
            return result
        finally:
            with self.lock:
                self.active.discard(slot)
                if stop:
                    if session not in self.stopped and len(self.stopped) >= 1024:
                        self.stopped.pop(next(iter(self.stopped)))
                    self.stopped.setdefault(session, set()).add(path)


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


def _bind(ctx, operation, required, fields, key, guard):
    def describe(args):
        fields = TOOLS["executor_describe"][3]
        return json.loads(
            _bind(ctx, "describe", "path", fields, key, guard)(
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
                route = args["input"].get("input")
                if live.get("input_layout"):
                    account = args["input"].get("accountId")
                    if (
                        not isinstance(route, dict)
                        or account is None
                        or (isinstance(account, str) and not account.strip())
                    ):
                        raise ValueError(
                            'Missing required nesting. Use "input": {"accountId": "ID", "input": {...}}. Copy the selected account ID from the live signature and preserve all action fields and limits.'
                        )
                path = route.get("path") if isinstance(route, dict) else None
                if isinstance(route, dict):
                    _shape(live["items"][0]["signature"], route.get("query"))
                required_path = live.get("required_path", [])
                missing = [
                    k
                    for k in required_path
                    if not isinstance(path, dict) or k not in path or path[k] in ("", None)
                ]
                if missing:
                    raise ValueError(
                        "Missing input.input.path fields: "
                        + ", ".join(missing)
                        + ". Never invent or reuse an ID for a different role. For a collection, search for list in the same app."
                    )
        except ValueError as exc:
            return json.dumps({"error": str(exc), "dispatched": False, "expected": list(fields)})
        if operation == "call":
            return guard.dispatch(
                kwargs.get("session_id"), args["path"], lambda: send(args, params)
            )
        return send(args, params)

    def send(args, params):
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
            data = dict(data)
            data.pop("input_layout", None)
            data.pop("required_path", None)
            data.pop("paging", None)
            data = {
                **data,
                **_shape(matches[0]["signature"]),
                "items": matches,
                "action_ref": ref,
                "next_tool": "executor_call",
            }
        if operation == "search":
            if not isinstance(data.get("items"), list):
                return _error("Missing Executor search results. Check the native schema.")
            data = dict(data)
            data.pop("action_ref", None)
            data.pop("next_tool", None)
            data["items"] = [_candidate(item) for item in data["items"]]
            if any(
                isinstance(i, dict) and ("required_path" in i or "paging" in i)
                for i in data["items"]
            ):
                data["selection_hint"] = (
                    "For a collection, prefer a list action with paging and only known parent fields. For a specific or default object, use the matching getter. Never list a broader collection to guess the default."
                )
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
    guard = _TurnGuard()
    if hasattr(ctx, "register_hook"):
        ctx.register_hook("on_session_end", guard.end)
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
            handler=_bind(ctx, operation, required, fields, key, guard),
        )
