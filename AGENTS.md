# Elenia Aina: Home Assistant custom integration

Custom integration, domain `aina`, name "Elenia Aina", for electricity data from Elenia's Aina customer service (Finnish grid operator). Distributed through HACS from this repo.

- Don't rename to `elenia`: that domain is already taken on HACS. The existing `jrmattila/ha-elenia` integration was considered and deliberately not adopted.
- Status: bootstrapped from `ludeeus/integration_blueprint`. `api.py` still calls the blueprint's placeholder API and `sensor.py` has a single placeholder sensor; the Elenia client, entities and statistics are the next work.

## Layout and commands

- `custom_components/aina/`: the integration. `tests/`: pytest suite. `config/`: dev HA config dir (only `configuration.yaml` is tracked).
- Python 3.14 (`requires-python >=3.14.2`, as HA requires), managed with uv. No `requirements*.txt`; everything is in `pyproject.toml` and `uv.lock`, which is committed.
- Dependency groups: `ha` (Home Assistant and its test package), `lint` (ruff), `dev` (both plus colorlog; uv's default group).
- `scripts/setup` (`uv sync`), `scripts/develop` (HA on :8123 with `custom_components/` on `PYTHONPATH`), `scripts/lint`, `scripts/test` (pytest, args passed through), `scripts/check-ha-constraints` (lock vs HA's runtime pins; also in CI).
- CI (`.github/workflows/`): `lint.yml` (ruff check and format), `test.yml` (pytest), `validate.yml` (hassfest and HACS validation). Actions are pinned by commit SHA with the tag in a comment. Dependabot is the only update bot.
- Ruff config is in `pyproject.toml`, `select = ["ALL"]` with a few ignores, based on HA core.

## Tests

- The test package is `pytest-homeassistant` (published from `home-assistant/core`, `packages/pytest-homeassistant`), not `pytest-homeassistant-custom-component`. The latter was deprecated in Nov 2026; its last release pins HA 2026.10.4. Don't install both: their fixtures overlap.
- The plugin loads automatically and the `hass` fixture enables custom integrations; no `enable_custom_integrations` wrapper is needed. Import helpers from `pytest_homeassistant.common` (`MockConfigEntry`, `load_fixture`, ...).
- Its pytest settings (`asyncio_mode = "auto"`, `-p no:respx`, `pythonpath = ["."]`) come from that package's README; keep them.
- Sockets are blocked (pytest-socket). Patch the API client or mock HTTP; never hit Elenia from tests. Use made-up identifiers in fixtures.

## Bumping Home Assistant

`pytest-homeassistant` pins `homeassistant` exactly, so they move together, by hand (Dependabot ignores both):

1. Set the same version for `homeassistant` and `pytest-homeassistant` in the `ha` group of `pyproject.toml`.
2. Set `homeassistant` in `hacs.json` (the minimum HA version for users).
3. `uv lock` and `uv sync`, then `scripts/check-ha-constraints`. If it lists mismatches, replace `[tool.uv] constraint-dependencies` with what it prints (dropping pins it no longer lists) and lock again.
4. `scripts/test` and `scripts/lint`.

Why the constraints: HA pip-installs its own pinned versions (`homeassistant/package_constraints.txt`) into the venv at startup. If `uv.lock` disagrees, every `uv run` and every HA start swap packages back and forth under each other.

## Elenia Aina API (probed 2026-12-13)

There is no public API or documentation. This was reverse-engineered from the web apps (`https://aina.elenia.fi/assets/index-*.js` for auth, `https://ainalab.aws.elenia.fi/assets/index-*.js` for data, config `apiHost=https://public.sgp-prod.aws.elenia.fi`, prefix `/api/gen`) and one live probe.

### Auth chain

Use one HTTP client with a cookie jar for steps 1–3.

1. `POST https://api.aina.elenia.fi/api/auth/login/credentials-authentication` with `{email, password}` → cookies `sessionId`, `csrf_token`, `access_token`, `id_token`, `refresh_token`.
2. `POST https://api.aina.elenia.fi/api/auth/access/token/{userId}` (cookies plus `x-csrf-token` header) → cookie `applications_token`. `{userId}` is the customership's userId: discover it from `/api/auth/user` or `/api/customerships`, never hardcode it. The current web app calls `/api/auth/access/token/{userId}/v2` (and `/v2/bearer`); the old path still works.
3. `GET {GEN}/customer_data_and_token` with `Authorization: Bearer {applications_token}` → `{token, customer_datas: {<customer id>: {gsrns, meteringpoints, connectionpoints, subscription_contracts, customer, ...}}, customerships, ainalab_info}`. Discover the customer ID and GSRN here.
4. The service `token` is an HS256 JWT with payload `{company, customerships, strongIdentification, valid_until_utc}`, valid for 2 h. Renew it proactively before `valid_until_utc` instead of waiting for failures.

`POST https://api.aina.elenia.fi/api/auth/refresh` (cookies plus `x-csrf-token`, no body) refreshes the Aina session; use it instead of a fresh password login when the Aina tokens expire.

### Data endpoints

`GEN = https://public.sgp-prod.aws.elenia.fi/api/gen`, all with the Bearer service token.

| Endpoint | Params | Returns | Depth / lag |
|---|---|---|---|
| `meter_reading` | `customer_ids, gsrn, day=YYYY-MM-DD` (or `count=100`) | List of 5-min register readings: `dt` (naive UTC), `a` (import register, Wh), `a1..a3` (phases), `a_` (export), `r*` (reactive), `quality`, `source`, `modified` | 60 days (404 beyond; the web app blocks >62 d). Lag about 15 min |
| `meter_reading_yh` | `gsrn, customer_ids, year=YYYY, timestep=PT1H` | `{year, timestep, months: [{month, hourly_values: [{t (UTC, Z), v (Wh)}], hourly_values_netted, hourly_values_reactive, hourly_values_community}]}` | Full years, no gaps, up to the end of yesterday (local). Zeros before the contract start |
| `meter_reading_yh` | `year=YYYY-MM-DD, timestep=PT15M` | Same shape, 96 15-min values for one day | Back to at least the contract start; `401 unauthorized customer` before it |
| `market_prices` | `year=YYYY` | `{month: {day: [{t_utc, v}]}}`, hourly spot | 2023 onward seen. Unit unconfirmed (likely c/kWh) |
| `market_prices_15min` | `day=YYYY-MM-DD` | `[{startTime, endTime, value}]` | Today seen |
| `user_energy_price` | `gsrn, customer_id` | `{market, price, margin, basic_fee, default, *_production}` | `default: true` may mean Aina's calculator default, not the contract |

Seen in the bundle but not probed: `average_consumption, connectionpoints, consumption_alarm, device_info, edm_measurement, heating_degree, invoice, invoicing_report, price_list, relay_control, relay_market, pcalc_costs`.

Errors are JSON: `{"error": "not found"}` (404), `{"error": "unauthorized customer"}` (401).

### Gotchas

- `dt` in `meter_reading` is naive UTC: local day `D` starts at `D-1T22:00:00` in winter. Parse it as UTC; reading it as local time shifts price matching by 2–3 h.
- Near local midnight, `day=today` can return `[]`. Handle the empty list.
- Use `meter_reading?day=today` for live entities. Use `meter_reading_yh` (PT1H per year, PT15M per day where finer detail matters) for statistics and backfill, and re-import the trailing days to absorb late corrections.

## Integration design

### Decided

- Entities:
  - Meter reading: the import register `a`, unit Wh, `device_class: energy`, `state_class: total`. This one is designed to take over an existing entity id that carries years of long-term statistics, so its unit and classes must not change.
  - Energy today: `a(now) − a(local midnight)`, unit Wh, `device_class: energy`, `state_class: total_increasing`. HA's docs give "a daily amount of consumed gas" as the example for this class. Any drop of more than 10% between updates counts as a new cycle, so the value must reach 0 only at local midnight: keep the last value (or go unavailable) when `day=today` is empty, and never let a baseline correction produce a large dip.
  - Cost today, spot and fixed: unit `EUR` (HA's docs require an ISO 4217 code, so not `€`), `device_class: monetary`, `state_class: total` with `last_reset` = local midnight. `monetary` allows only `total`, and the docs prescribe `last_reset` for a value that resets and can also go down. Spot cost today can go down, because Finnish spot prices can be negative.
  - These "today" sensors don't need to stay compatible with the statistics of the entities they replace; pick classes on their own merits (HA developer docs, `docs/core/entity/sensor.md`, checked 2026-12-19 against HA 2026.12.2's `DEVICE_CLASS_STATE_CLASSES`).
- Statistics: external statistics `aina:grid_energy` (for the Energy dashboard) and `aina:energy_cost`, backfilled from the hourly data. A price change must not rewrite past costs.
- Optional: a backfilled external statistic comparing spot and fixed cost (`market_prices?year=` from 2023).

### Proposed (not yet confirmed)

- Config flow: Aina username and password, plus a fixed energy price in c/kWh. The price lives in an options flow so it can change without re-adding the integration.
- Auth: Aina has no third-party OAuth (it's a backend-for-frontend with cookie tokens), so HA's `application_credentials` / OAuth2 flow doesn't fit. Proposed: log in once, keep the session alive with `/api/auth/refresh`, renew the service token before `valid_until_utc`, and raise `ConfigEntryAuthFailed` (with a reauth step) when the refresh fails.

### Open

- Price settings beyond the fixed c/kWh: transfer price, basic fee, VAT included or not, and dated rates for the cost backfill.
- The `refresh_token` cookie lifetime (`Max-Age`/`Expires`), and whether `/api/auth/refresh` works from a non-browser client. If the refresh lasts weeks, store tokens and ask for the password only on reauth.
- The `market_prices` unit, and what `user_energy_price` `default: true` means.

## Privacy

- This repo is public. Never commit personal identifiers: customer ID, GSRN, metering point, userId, email, tokens, cookies, or raw API responses. Discover them at runtime; use made-up values in tests and fixtures.
- Keep raw probe output outside the repo (a scratchpad). Keep live probes small: one login, few calls.
- `.notes/` is gitignored and may hold local planning notes, including the maintainer's own migration plan. Don't copy installation-specific details from it into tracked files.
