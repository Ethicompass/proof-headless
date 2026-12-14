# Work on this repository

```sh
uv sync
uv run ruff check . && uv run ruff format .
uv run mypy
uv run pytest -q -m "not appliance"
```

Tests marked `appliance` need the real host: a GPU, a docker daemon and served models.
Branches, commits and releases are in [CONTRIBUTING.md](../CONTRIBUTING.md).
