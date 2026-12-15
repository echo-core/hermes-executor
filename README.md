# Hermes Executor

Find connected apps and inspect live action signatures through a profile's existing
[Executor](https://executor.sh) MCP server. One native Python plugin provides
the `executor:routing` skill and discovery tools.

Open Settings → Plugins → Executor. Select the connection and profile,
choose **Action mode** below the connection controls and click **Save mode**.
Reload the plugin and start a fresh chat after changing mode.

| Mode | Helper access |
| --- | --- |
| Restricted (default, including upgrades) | Only reviewed read paths through `executor_reads`. Existing lists are preserved. |
| Native | Any live action allowed by Executor through `executor_actions`. No path list needed. **Writes may run immediately** depending on server policy. |
| Discovery | Search, descriptions and guidance only. |

The selector controls plugin helpers only. Direct MCP access remains subject
to its own policy. Keep profile authorization and delegation rules in place.
A signed reference confirms a current description. It never grants permission.


| Tool | Inputs |
| --- | --- |
| `executor_find` | Search words in `query`. For a named app set its `namespace`, set `limit` or pass the returned `next` fields. |
| `executor_describe` | One exact `path` from search. Require the same `namespace` to reject cross-app paths before fetching the live signature. |
| `executor_guidance` | An `app` slug lists guidance. Add a skill `name` to read it. |
| `executor_call` | The same `namespace` and `path`, the returned `read_ref` or `action_ref` and the complete `input` object matching the live signature. |

For Restricted reads set `reads_only` to true on `executor_find`. This filters one
live page locally. Follow `next` even if the page is empty. The optional
`remaining_unfiltered` count includes matches outside the read list.
Omit the filter for general discovery and native operations.

Search reports `read_paths_on_page` for the current results and marks each
matching item with `read_enabled`. Always check the signature before calling.
The action helper fetches the signature again before dispatch and rechecks
permission. Repeat description after a plugin reload or signature change.
For a helper-only session, keep the native connection configured and omit
its model-facing toolset. Verify the actual visible tools before use. Native
resume requires a surface with that capability.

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
- Under Agent settings verify the target agent and optionally edit Restricted mode read paths
  as a JSON array of exact paths. The separate server grant below is still
  required. The UI never grants itself MCP access.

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

Set `plugins.entries.executor.settings.mode` to `native`, `restricted` or
`discovery`. For Restricted mode set
`plugins.entries.executor.settings.read_paths` to a list of exact paths
reviewed as read-only for this profile. Use no wildcards. Verify each action
and its input capabilities before granting it. Enable the corresponding action toolset in
the session to expose the helper. This list limits only the helper, not
the underlying MCP server or direct native tool access.

Enable the discovery toolset, the existing MCP connection and skills in
the target session. Add `executor:routing` to `skills.auto_load` for persistent
guidance, preserving other entries. Disable older routing copies after keeping
any account, approval and delegation rules in the profile. Start a fresh chat
and ask for an action signature without running the action.

## Rollback

Restore prior skill and toolset choices, remove the mode, read list and the plugin's MCP grant and
disable the plugin with `hermes plugins disable executor`. The native MCP
connection remains independent. Moving from the portable preview to the
Python plugin requires reviewing the new code and granting access explicitly.

See [design and acceptance](docs/design.md), [contributing](CONTRIBUTING.md)
and the [changelog](CHANGELOG.md).
