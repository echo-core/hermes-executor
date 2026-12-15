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
and leaves retries to the caller. In Restricted mode the helper checks the active profile's exact path list at each call.
It validates the envelope and forwards the complete input object once.
Executor validates action-specific fields. The helper checks both result
levels and preserves pending requests for native resume. It cannot determine
whether a configured path is safe to read. The operator owns that review.

## Connection settings

The agent registers a read-only policy RPC scoped by Hermes. It returns
the URL lock state, whether the plugin has an MCP grant and the configured mode and reviewed
path count. It returns no URL, credentials or raw configuration. Unsupported
configuration backends and policy errors fail closed. The desktop page reads
server summaries and uses native add and test RPCs. Hermes rejects duplicate
names. The profile selection includes the connection ID. Switching routes
remounts the form and cancels pending OAuth work. The mode selector rechecks the route policy and writes only mode through
`plugins.manage` settings, then reads the policy back. The separate built-in
Agent settings form uses Hermes's settings scope selector.

## Action policy and recovery

Native delegates one exact action to Executor through the existing profile
connection. It ignores the read list and never labels a result safe to read.
Discovery omits dispatch. A missing mode keeps Restricted behavior. Invalid
values select Discovery. A changed mode blocks dispatch until re-registration.
Use server grants for enforceable limits across all clients.

Executor [checks grants at call and resume](https://github.com/UsefulSoftwareCo/executor/blob/executor%402.0.0-beta.90/packages/mcp-auth/src/implementation/backend.ts#L477-L503).
A grant may permit immediate execution. The helper neither authorizes requests
nor resumes them. Preserve the original request ID, operation and elicitation.
After a human decision, follow the live native resume schema in the same
session. Browser approval can require only the ID. Other clients require a
response as well. Never synthesize consent. Wait on busy, stop on unavailable
or ambiguous results and check the original outcome before any further work.
Offline fixtures exercise the handoff. Verify actual approval and refusal
with a controlled fixture before relying on a new server policy.

## Restricted read discovery

Generic MCP annotations describe the discovery and dispatch tools. They
do not establish permissions for the actions passed to those tools.
Use only exact profile-reviewed paths, including for actions whose names
suggest reads. Check the deployed input and operation before adding a path.
The filter narrows visible actions on each page. It leaves the native
cursor and availability warnings intact. It is not a permissions boundary.
Profile grants cover the entire action, including optional input fields.

## Action references

Describe requires an app namespace matching the exact path. For enabled
actions a short keyed digest binds the mode, both fields and the live signature to
the current plugin registration. The key stays in memory. Before dispatch
the plugin describes the action again, compares the reference and checks
the current policy again. This costs one additional MCP description per call.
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

## Acceptance

Run the offline checks and inspect registration in a single test profile.
Confirm both explicit and persistent skill loading with the skills toolset
enabled. Disable legacy guidance during comparisons. Verify all four helpers
against a bounded read, including the native action result and request trace.
Distinguish a model choosing native discovery from a successful helper call.
Check disabled access, two-profile isolation, malformed arguments and rollback.
Restore the prior settings and verify native discovery after removal.
