# Design and acceptance

The portable Agent Plugins v1 loader registers one read-only skill from
`skills/routing/SKILL.md`. Hermes resolves it by qualified name. The model
calls the native MCP tools directly. Discovery results stay in the originating
session. This package maintains no catalog, tokens or shared account state.

The skill distinguishes the outer Hermes deferred invocation from the inner
Executor action. Guidance can reduce mistakes but cannot validate model
output. Compare errors and retries against the existing profile guidance
before adding any helper. Hermes 1.0.4 grants plugin MCP access per server,
so this version requests no plugin MCP allowlist.

## Read-only pilot

1. Record the existing tool inventory and routing guidance for one test profile.
2. Check startup warnings, one plugin entry, one existing connection, skill
   discovery and explicit loading in a new main session. Repeat with auto-load.
3. Search for a listing action, describe its inputs and use a bounded read
   with live identifiers. Check nested outcomes without recording private data.
4. Use fixtures for malformed inputs, approval pauses and ambiguous outcomes.
   Confirm no automatic approval or replay. Check that a second isolated test
   profile without a grant cannot use the first profile's connection.
5. Disable the plugin, restore prior guidance and verify the native connection
   still works. Keep wider rollout separate from this pilot.
