# Hermes Executor

Find connected apps and inspect live action signatures through a profile's existing
[Executor](https://executor.sh) MCP server. One native Python plugin provides
the `executor:routing` skill and discovery tools.

Connect once in **Settings → Plugins → Executor**. Manage apps, accounts,
permissions and approvals in Executor. Search and description use the live
connection for the selected profile. New actions require no plugin setup.

**Upgrading from 0.8 or earlier** — Review Executor grants first. The old
mode and read list are ignored, including on restricted and discovery-only
profiles. Any action allowed by Executor may run immediately. Keep user
authorization and delegation rules in the profile. If you explicitly limit
Hermes toolsets, review `executor_actions` before enabling it. Reload the
plugin and start a fresh chat. Old references and filters are invalid.

| Tool | Inputs |
| --- | --- |
| `executor_find` | Search words in `query`. For a named app set its `namespace`, set `limit` or pass the returned `next` fields. |
| `executor_describe` | One exact `path` from search. Require the same `namespace` to reject cross-app paths before fetching the live signature. |
| `executor_guidance` | An `app` slug lists guidance. Add a skill `name` to read it. |
| `executor_call` | The same `namespace` and `path`, the returned `action_ref` and the complete `input` object matching the live signature. |

Follow `next` even on empty pages. Compare `required_path` and `paging` when
present. A collection usually needs just the parent identifiers. A getter
for one child requires its own ID. Keep the requested scope and limits.
After a pending or uncertain result, check the original operation. In a
Hermes session the helper blocks another dispatch of that action for
the rest of the turn, including calls with changed arguments.

The helper checks the signature again
before dispatch. Describe again after a plugin reload or signature change.
Keep native resume available for pending requests. Never replay an
uncertain action.

## Settings

Open Settings → Plugins → Executor on Hermes Desktop or Webapp. Confirm
the connection and profile shown on the page before acting. The agent
plugin and its desktop entry should be installed together. An Electron
client on another machine needs its own desktop copy of the same version.

- An administrator-pinned URL is displayed read-only. If the policy cannot
  be checked, the page blocks edits. A new standalone connection accepts
  an HTTPS URL without credentials, query parameters or fragments.
- Save and connect adds a native server named `executor` with the OAuth
  scope `mcp offline_access`. Hermes handles sign-in and reconnection.
  Use Open Connectors to edit an existing endpoint. The plugin never removes
  a server or moves credentials to another URL.
- Saved credentials indicate a prior sign-in. Test connection checks that
  the server responds and exposes the expected tools. It runs no app action.
- Hermes controls whether the plugin can use this server. The page reports
  missing access and incomplete tool support. It never grants itself access.

The desktop entry uses the installed 1.0.4 SDK. For an offline component test
with Hermes Desktop dependencies installed, run
`HERMES_DESKTOP_DIR=/path/to/hermes-agent/apps/desktop node --test tests/settings.test.mjs`.

## Development install

Target Hermes 1.0.4. Use an owner account with a working OAuth MCP server
named `executor`. Review the source first. Hermes grants plugins access per
server, including write-capable tools. The plugin uses search, describe, skills and single-action call.
Native approval responses stay with the user.

From a clean checkout, run the following in the selected profile.

```sh
hermes plugins install "file://$PWD" --ref "$(git rev-parse HEAD)" --enable
hermes config set plugins.entries.executor.mcp_allowlist '["executor"]'
hermes plugins list
```

Enable `executor_discovery`, `executor_actions`, the native connection and skills in
the target session. Add `executor:routing` to `skills.auto_load` for persistent
guidance, preserving other entries. Disable older routing copies after keeping
any account, approval and delegation rules in the profile. Start a fresh chat
and ask for an action signature without running the action.

## Rollback

Restore prior skill and toolset choices, remove the plugin's MCP grant and
disable the plugin with `hermes plugins disable executor`. The native MCP
connection remains independent. Moving from the portable preview to the
Python plugin requires reviewing the new code and granting access explicitly.

See [design and acceptance](docs/design.md), [contributing](CONTRIBUTING.md)
and the [changelog](CHANGELOG.md).
