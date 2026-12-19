# Elenia Aina for Home Assistant

A Home Assistant custom integration (domain `aina`) for electricity consumption data from [Elenia Aina](https://aina.elenia.fi), the customer service of the Finnish grid operator Elenia.

**Status: early development.** The repository is bootstrapped from [`ludeeus/integration_blueprint`](https://github.com/ludeeus/integration_blueprint); the Elenia API client and sensors are not implemented yet.

## Planned features

- Config flow with Aina username and password, and an options flow for a fixed energy price.
- Live sensors: meter register (Wh), energy today, cost today (spot and fixed).
- Long-term statistics backfilled from Elenia's hourly data.

## Development

Open the repository in the devcontainer (`.devcontainer/`), or install [uv](https://docs.astral.sh/uv/) and run `scripts/setup`.

| Command | What it does |
| -- | -- |
| `scripts/setup` | `uv sync`: Home Assistant, test tooling and ruff into `.venv` |
| `scripts/develop` | Runs Home Assistant on <http://localhost:8123> with this integration loaded from `custom_components/` |
| `scripts/lint` | `ruff format` and `ruff check --fix` |
| `scripts/test` | `pytest` (extra arguments are passed through) |

The target Home Assistant version is pinned in `pyproject.toml` and `hacs.json`; see `AGENTS.md` for how to bump it.

## License

MIT, see [LICENSE](LICENSE).
