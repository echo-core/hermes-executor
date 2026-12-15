# Hermes Executor

Find connected apps and use their actions through [Executor](https://executor.sh)
in Hermes Agent. One portable plugin supplies the `executor:routing` skill.
It teaches Hermes how to find an action, check its inputs and handle a paused
request without repeating it.

The plugin uses the active profile's existing MCP server named `executor`.
It has no runtime dependencies, credentials, server definitions or executable
handlers. Each profile keeps its own grants and routing rules.

## Try the development version

Use a clean checkout of the feature branch and a test profile with a working
[Hermes MCP connection](https://hermesagent.com/docs/user-guide/features/mcp).
From the checkout root, run the following as the profile owner.

```sh
hermes plugins install "file://$PWD" --ref "$(git rev-parse HEAD)" --enable
hermes plugins list
```

Start a fresh session. Ask Hermes to load `executor:routing` with `skill_view`
and find a folder listing action without running it. Check that it returns
an exact path and required inputs from the connected catalog.

For automatic loading, add `executor:routing` to the profile's existing
`skills.auto_load` list. Preserve other entries. If replacing standalone
guidance, keep a rollback copy and move account and delegation rules into
the profile first. Avoid loading both routing guides together.

## Disable

Remove the optional auto-load entry and restore any previous routing guidance.
Run `hermes plugins disable executor` and start a new session. The original
MCP connection remains available independently.

See [design and acceptance](docs/design.md), [contributing](CONTRIBUTING.md)
and the [changelog](CHANGELOG.md). This is a development build targeting
Hermes 1.0.4. Live profile acceptance is pending.
