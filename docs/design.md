# Design and acceptance

Each handler closes over its registering Hermes context. The only MCP entry
point is `ctx.call_mcp` on the configured executor server. No new connection,
credential storage, shared state, app catalog or background work is needed.
The plugin never accepts a target server or operation from the caller.
Hermes enforces its MCP trust policy. The per-server allowlist grants more
authority than the four operations used here. Audit changes before updating.

Search preserves pagination and partial availability. Description requires
an exact match and returns Executor's signature verbatim. Guidance reads live
app skills. Results are untrusted. The plugin reports incomplete results
and stops after uncertain results.
It validates the envelope and forwards the complete input object once.
Executor validates action-specific fields. The helper checks both result
levels and preserves pending requests for native resume.

## Action selection and repeated requests

Search preserves server ordering. Compact input types and full signatures
provide optional path and pagination hints. For simple generated routes
the helper checks required account and input nesting, missing path values
and unsupported paging fields in closed, flat queries before dispatch. These checks are partial.
Executor validates the actual payload. No app names, model branches or
action catalog are involved.

The guard belongs to one registration. With a Hermes session ID it reserves
an action path during dispatch. Concurrent calls on that path must be
serialized, including calls targeting different accounts. Success releases
the path for pagination. Other outcomes hold it through the turn, even if
the caller changes arguments or describes the action again. The documented
`on_session_end` hook clears stopped paths. The guard retains no inputs,
outputs or approval data. It bounds retained stopped sessions at 1024.
Guards do not span restarts, reloads, different paths, native MCP calls or
invocations lacking a session ID. This cannot guarantee exactly-once execution.
Never retry an unresolved request on a later turn without checking its status.

## Connection settings

The agent registers a read-only policy RPC scoped by Hermes. It returns
the URL lock state and whether the plugin has an MCP grant.
It returns no URL, credentials or raw configuration. Unsupported
configuration backends and policy errors fail closed. The desktop page reads
server summaries and uses native add and test RPCs. Hermes rejects duplicate
names. The profile selection includes the connection ID. Switching routes
remounts the form and cancels pending OAuth work.

## Action policy and recovery

Executor controls app access. Search returns its live results. The plugin
never infers permissions from action names or MCP annotations. The only
dispatch helper submits one exact action through the profile connection.

Executor [checks grants at call and resume](https://github.com/UsefulSoftwareCo/executor/blob/executor%402.0.0-beta.90/packages/mcp-auth/src/implementation/backend.ts#L477-L503).
A grant may permit immediate execution. The helper neither authorizes requests
nor resumes them. Preserve the original request ID, operation and elicitation.
After a human decision, follow the live native resume schema in the same
session. Browser approval can require only the ID. Other clients require a
response as well. Never synthesize consent. Wait on busy, stop on unavailable
or ambiguous results and check the original outcome before any further work.
Offline fixtures exercise the handoff. Verify actual approval and refusal
with a controlled fixture before relying on a new server policy.

## Action references

Describe requires an app namespace matching the exact path. A short
keyed digest binds both fields and the live signature to
the current plugin registration. The key stays in memory. Before dispatch
the plugin describes the action again, compares the reference and leaves
access checks to Executor. This costs one additional MCP description per call.
A reference can repeat across chats in that registration. It conveys no
authorization and does not prove the model understood the signature.
The caller supplies the namespace. The plugin cannot infer user intent
when both namespace and path specify the wrong allowed app.

## Tool visibility

Hermes 1.0.4 defers plugin tools by default. Its public register_tool has no
per-tool eager option. The profile-wide `tools.tool_search.enabled` setting
of `"off"` exposes all enabled schemas directly, increasing context use.
The plugin supports either mode and never changes that setting. For a
controlled comparison record the original setting, verify the actual tool
surface in fresh sessions and restore the original setting afterward.

The [plugin API](https://github.com/NousResearch/hermes-agent/blob/8742d763e09a128d732141fd738561d77043eed0/hermes_cli/plugins_context.py)
has no direct-visibility registration flag. The [classifier](https://github.com/NousResearch/hermes-agent/blob/8742d763e09a128d732141fd738561d77043eed0/tools/deferral.py)
automatically considers non-core plugin toolsets deferrable. The defer
list cannot selectively exempt these helpers. A per-tool opt-out requires
upstream support. Keep the user's normal tool visibility setting.

## Acceptance

Run the offline checks and inspect registration in a single test profile.
Confirm both explicit and persistent skill loading with the skills toolset
enabled. Disable legacy guidance during comparisons. Verify all four helpers
against a bounded read, including the native action result and request trace.
Distinguish a model choosing native discovery from a successful helper call.
Check disabled access, two-profile isolation, malformed arguments and rollback.
Restore the prior settings and verify native discovery after removal.
