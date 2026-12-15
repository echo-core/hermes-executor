# Changelog

## v0.10.0

- First stable release of the bundled routing skill, four live action
  helpers and profile-specific connection settings.
- Preserve native Executor OAuth, approvals and advanced tools.
- Review Executor grants before updating from 0.8 or earlier. Local
  permission modes and read lists no longer restrict actions.
- See the [upgrade guide](docs/releases/v0.10.0.md).

## 0.10 preview

- Accept JSON-quoted app, router and action names in action paths and preserve their exact spelling.

- Show path requirements and paging fields from live schemas.
- Catch missing account nesting, route values and unsupported page limits on simple routes.
- Block concurrent and unresolved repeats of the same action within a turn.

## 0.9 preview

- Breaking change. Executor manages action permissions. Existing modes and
  read lists no longer limit helpers. Review server grants before upgrading.
- Use `action_ref` and `executor_actions` across apps. Remove `reads_only`.
- Keep connection setup and diagnostics together on the Executor page.

## 0.8 preview

- Show Action mode and Save mode directly on the Executor connection page.

- Choose Native, Restricted or Discovery once per profile. Keep Restricted on upgrades.
- Recheck live signatures and mode before dispatch. Preserve pending requests for human review.

## 0.7 preview

- Add profile-scoped desktop connection settings, native OAuth controls and a read path editor.

## 0.6 preview

- Filter live searches to the profile's reviewed reads while preserving pagination.

## 0.5 preview

- Require matching app namespaces and verify live read references before dispatch.

## 0.4 preview

- Highlight permitted reads on each search page and clarify direct calls and dependent IDs.

## 0.3 preview

- Add a default-deny single-read helper, scoped suggestions and invocation examples.

## 0.2 preview

- Add three profile-scoped discovery tools through the native Hermes MCP client.

## 0.1 preview

- Bundle the Executor routing skill as a portable Hermes plugin.
- Keep development dependencies under dev/ so Hermes can enable the skill without Python dependency consent.
