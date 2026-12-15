# Contributing

Fetch origin before branching. Use feature branches and Conventional Commits.
Target dev for development and promote dev to main by pull request after
checks and scoped acceptance. Until dev exists, base bootstrap work on main.
Never push directly to main, master or dev. Never force-push.

```sh
uv sync --locked
uv run --locked prek install --force
uv run --locked prek run --all-files --stage manual
uv run --locked --offline python -m pytest -q
```

Keep remote hooks pinned to full commit IDs. Tests use no live accounts or
provider APIs. To check the package with a local Hermes checkout, run
`python tests/native_loader.py` with that checkout on PYTHONPATH and its
Python dependencies available.
