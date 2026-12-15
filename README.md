# Hermes Executor

Use [Executor](https://executor.sh) from Hermes to find connected apps, inspect
live action signatures and run individual actions. Each Hermes profile uses
its own native Executor MCP connection and OAuth sign-in.

**Already installed?** Open **Hermes Market → Plugins → Executor** in the
Web UI. Click the **⚙ Settings** cog under the plugin, then follow
[Connect your profile](#connect-your-profile).

**Upgrading from 0.8 or earlier?** Review your grants in Executor first.
Local modes and read lists no longer restrict the helpers. Any action
allowed by Executor may run immediately. Keep authorization and delegation
rules in the profile. Start a fresh chat after updating.

## Version requirements

- **Hermes 1 or later** with plugin MCP access, profile RPCs and bundled
  skills. Use a matching Web UI or Desktop client. Keep the Agent and
  Desktop components of this plugin on the same version.
- **Executor 2 or later** with OAuth and the MCP tools `search`, `describe`,
  `skills`, `call` and `resume`. Use **Test connection** to check your endpoint.

Verified with Hermes 1.0.4. The plugin uses the Hermes runtime and needs
no separate Python packages or Node.js installation. For development
dependencies and tests see [Contributing](CONTRIBUTING.md).

## Install and enable

If your administrator already installed the plugin, skip the install command.
Otherwise, use an account with repository access. From a clean Git checkout
of the reviewed plugin revision, run these commands on the Hermes Agent host.
For a named profile, put `--profile work` immediately after `hermes` in
each command, replacing `work` with the profile name.

```sh
hermes plugins install "file://$PWD" --ref "$(git rev-parse HEAD)" --enable
hermes plugins list
```

This pins the checked-out commit. Keep the checkout available for updates.
The profile owner must also allow the plugin to call the native server.
Review the plugin first. The grant covers the entire server, including
write-capable tools. If this profile has no existing grant for the plugin, run

```sh
hermes config set plugins.entries.executor.mcp_allowlist '["executor"]'
```

If the list already contains entries, preserve them and add `executor` once.
Repeat Agent setup for each profile that needs access.

## Settings

### Connect your profile

1. In the Web UI, open **Hermes Market → Plugins → Executor**.
2. Enable **Agent** for the intended profile and **Desktop** for the app.
   The Web UI also uses the Desktop component. If the cog is missing,
   rescan or reload the app and check both switches. A separate Desktop
   client on another machine needs its own copy of the Desktop component.
3. Click the **⚙ Settings** cog under Executor. On the **Executor connection**
   page, check **Connection and profile** before signing in.
4. Choose the matching case below. Complete OAuth in Hermes if prompted.
5. Click **Test connection**. This checks the server and tool list without
   running an app action. **OAuth credentials saved** only means a previous
   sign-in was saved. Check for a separate plugin access warning too.

| What you see | What to do |
| --- | --- |
| Empty, editable **Server URL** | Enter your Executor HTTPS MCP endpoint without credentials, query parameters or fragments. Click **Save and connect**. Hermes creates the native server named `executor`. |
| Prefilled **Server URL** | Use **Connect** if sign-in is required. If already signed in, test first. Use **Reconnect** to sign in again. |
| Existing server needs changes | Use **Open Connectors**. The plugin cannot edit an existing endpoint. If an administrator manages the URL, ask them to change it. |
| Policy unavailable or disabled server | Check that Agent is enabled for the selected profile. Check the native server in Connectors, then click **Refresh**. |
| Missing plugin access | Ask the profile owner to check the [MCP grant](#install-and-enable). Signing in again does not grant the plugin access. |

Manage app accounts, permissions and approvals in Executor. You do not need
to add a second MCP connection or configure each action in Hermes.

### Check a new chat

Start a fresh chat in the selected profile. Try “Use Executor to find an
action in one of my connected apps and show its inputs without running it.”

If you explicitly limit toolsets, include `executor_discovery`,
`executor_actions`, skills and the native Executor tools. For automatic
guidance, add `executor:routing` to the profile's `skills.auto_load` list.
Preserve other entries and remove duplicate legacy `executor-routing`
guidance after keeping any profile-specific rules.

## Helper reference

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

## Rollback

Restore prior skill and toolset choices, remove the plugin's MCP grant and
disable the plugin with `hermes plugins disable executor`. The native MCP
connection remains independent. Moving from the portable preview to the
Python plugin requires reviewing the new code and granting access explicitly.

See [design and acceptance](docs/design.md), [contributing](CONTRIBUTING.md)
and the [changelog](CHANGELOG.md).
