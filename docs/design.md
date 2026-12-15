# Design and acceptance

Each handler closes over its registering Hermes context. The only MCP entry
point is `ctx.call_mcp` on the configured executor server. No new connection,
credential storage, shared state, app catalog or background work is needed.
The plugin never accepts a target server or operation from the caller.
Hermes enforces its MCP trust policy. The per-server allowlist grants more
authority than the three operations used here. Audit changes before updating.

Search preserves pagination and partial availability. Description requires
an exact match and returns Executor's signature verbatim. Guidance reads live
app skills. Results are untrusted. The plugin reports incomplete results
and leaves retries to the caller. It does not validate or execute app actions.

## Acceptance

Run the offline checks and inspect registration in a single test profile.
Confirm both explicit and persistent skill loading with the skills toolset
enabled. Disable legacy guidance during comparisons. Verify all three helpers
against a bounded read, including the native action result and request trace.
Distinguish a model choosing native discovery from a successful helper call.
Check disabled access, two-profile isolation, malformed arguments and rollback.
Restore the prior settings and verify native discovery after removal.
