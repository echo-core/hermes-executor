# Hermes Executor

Find connected apps and inspect live action signatures through a profile's existing
[Executor](https://executor.sh) MCP server. One native Python plugin provides
the `executor:routing` skill and the `executor_discovery` toolset.

| Tool | Inputs |
| --- | --- |
| `executor_find` | Search words in `query`. For a named app set its `namespace`, set `limit` or pass the returned `next` fields. |
| `executor_describe` | One exact `path` from search. Pass the same `namespace` to reject cross-app paths before fetching the live signature. |
| `executor_guidance` | An `app` slug lists guidance. Add a skill `name` to read it. |

## Development install

Target Hermes 1.0.4. Use an owner account with a working OAuth MCP server
named `executor`. Review the source first. Hermes grants plugins access per
server, including write-capable tools. This package only requests search,
describe and skills. Keep actions and approvals on the native MCP interface.

From a clean checkout, run the following in the selected profile.

```sh
hermes plugins install "file://$PWD" --ref "$(git rev-parse HEAD)" --enable
hermes config set plugins.entries.executor.mcp_allowlist '["executor"]'
hermes plugins list
```

Enable the discovery toolset, the existing MCP connection and skills in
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
