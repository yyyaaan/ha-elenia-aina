"""DataUpdateCoordinator for Elenia Aina."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    AinaApiClientAuthenticationError,
    AinaApiClientError,
    AinaApiClientRateLimitError,
    MeterReading,
    PriceSlot,
)
from .const import CONF_FIXED_PRICE, DOMAIN, ELENIA_TZ, LOGGER, UPDATE_INTERVAL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import AinaConfigEntry


@dataclass(frozen=True)
class AinaSnapshot:
    """Values for one Finnish calendar day, as of the latest reading."""

    day: date
    day_start: datetime  # local midnight, the "today" sensors' last_reset
    latest: MeterReading | None
    energy_today_wh: int
    spot_cost_today_eur: float | None  # None while prices are missing
    fixed_cost_today_eur: float | None  # None without a fixed price option


def spot_cost_eur(readings: list[MeterReading], prices: list[PriceSlot]) -> float | None:
    """Price each 5-min step at the spot slot it started in; None if a slot is missing."""
    if not prices:
        return None
    total_cents = 0.0
    for previous, current in zip(readings, readings[1:], strict=False):
        slot = next((p for p in prices if p.start <= previous.time < p.end), None)
        if slot is None:
            return None
        total_cents += (current.import_wh - previous.import_wh) / 1000 * slot.c_per_kwh
    return round(total_cents / 100, 4)


class AinaDataUpdateCoordinator(DataUpdateCoordinator[AinaSnapshot]):
    """Fetch today's readings (and the day's prices, once) for the first metering point."""

    config_entry: AinaConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: AinaConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            config_entry=config_entry,
        )
        self._prices_day: date | None = None
        self._prices: list[PriceSlot] = []

    async def _async_update_data(self) -> AinaSnapshot:
        """Update data via the API client."""
        try:
            return await self._async_fetch()
        except AinaApiClientAuthenticationError as exception:
            raise ConfigEntryAuthFailed(exception) from exception
        except AinaApiClientRateLimitError as exception:
            raise UpdateFailed(exception, retry_after=exception.retry_after) from exception
        except AinaApiClientError as exception:
            raise UpdateFailed(exception) from exception

    async def _async_fetch(self) -> AinaSnapshot:
        client = self.config_entry.runtime_data.client
        now = dt_util.now(ELENIA_TZ)
        day = now.date()
        day_start = datetime.combine(day, time(), ELENIA_TZ)

        points = await client.async_get_metering_points()
        if not points:
            msg = "No metering points on this Aina account"
            raise UpdateFailed(msg)
        if len(points) > 1:
            LOGGER.debug("Account has %s metering points; using the first", len(points))

        readings = await client.async_get_meter_readings(points[0], day)
        previous = self.data if self.data and self.data.day == day else None

        if not readings:
            # Just after midnight the new day is empty: a real reset, keep the register value.
            if previous is not None:
                return previous
            latest = self.data.latest if self.data else None
            return AinaSnapshot(day, day_start, latest, 0, 0.0, self._fixed_cost(0))

        if readings[0].time != day_start:
            LOGGER.debug("First reading of %s is at %s, not midnight", day, readings[0].time)

        energy = max(readings[-1].import_wh - readings[0].import_wh, 0)
        if previous is not None:
            # total_increasing reads a dip as a new cycle; hold the day's high instead.
            energy = max(energy, previous.energy_today_wh)

        return AinaSnapshot(
            day=day,
            day_start=day_start,
            latest=readings[-1],
            energy_today_wh=energy,
            spot_cost_today_eur=spot_cost_eur(readings, await self._async_prices(day)),
            fixed_cost_today_eur=self._fixed_cost(energy),
        )

    async def _async_prices(self, day: date) -> list[PriceSlot]:
        if self._prices_day != day or not self._prices:
            self._prices = await self.config_entry.runtime_data.client.async_get_spot_prices(day)
            self._prices_day = day
        return self._prices

    def _fixed_cost(self, energy_wh: int) -> float | None:
        price = self.config_entry.options.get(CONF_FIXED_PRICE)
        if price is None:
            return None
        return round(energy_wh / 1000 * float(price) / 100, 4)
