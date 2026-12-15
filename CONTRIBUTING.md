# Contributing

Fetch origin before branching. Use feature branches and Conventional Commits.
Target dev for development and promote dev to main by pull request after
checks and scoped acceptance. Until dev exists, base bootstrap work on main.
Never push directly to main, master or dev. Never force-push.

```sh
uv sync --project dev --locked
uv run --project dev --locked prek install --force
uv run --project dev --locked prek run --all-files --stage manual
uv run --project dev --locked --offline python -m pytest -q
```

Keep remote hooks pinned to full commit IDs. Tests use no live accounts or
provider APIs. Keep development dependencies under dev/.

## Crow checks and releases

Base features on current origin/dev. Use a separate dev → main pull
request for each stable promotion. Require successful Crow PR checks
during review even where branch protection is unavailable. Limit push
access to trusted maintainers. Only merge reviewed workflow changes.

Crow runs the Python checks and Desktop settings tests for pushes,
pull requests, manual runs and tags. Run the Desktop suite locally with
Node 24 and the test-only dependencies under dev/.

```sh
npm ci --prefix dev --ignore-scripts --no-audit --no-fund
HERMES_DESKTOP_DIR="$PWD/dev" node --test tests/settings.test.mjs
```

1. After runtime acceptance prepare a stable X.Y.Z in plugin.yaml and a
   matching first version heading `## vX.Y.Z` in CHANGELOG.md. Write
   `docs/releases/vX.Y.Z.md` with title `# Hermes Executor vX.Y.Z`,
   changes, upgrade guidance and limitations. Review on a feature PR into dev.
2. Open dev → main. Crow checks the source branch, manifest, notes, links
   and local tags without a secret. Inspect the diff and both test suites.
3. Merging to main triggers live private repository checks. Crow verifies
   the latest main SHA and increasing version before creating a tag.
   The tag pipeline verifies ancestry, publishes the reviewed GitHub
   release and checks the result. Installed profiles stay pinned.
4. For a missing tag, run the manual release workflow on latest main with
   RELEASE_VERSION set to the reviewed tag. If the tag already exists at
   that commit, retry the tag pipeline. Never move a tag or overwrite
   conflicting notes. Use a new version for corrections.

Use Crow's .crow/ discovery and a repository secret named
`github_release_token` with GitHub Contents read/write for this repository
only. Enable push, tag and manual events, exclude PRs and allow command
steps. This credential also authenticates private metadata reads.
A webhook alone cannot grant publishing access.
