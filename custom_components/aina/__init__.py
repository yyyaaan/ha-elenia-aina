"""Elenia Aina electricity consumption for Home Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING

import aiohttp
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import AinaApiClient
from .coordinator import AinaDataUpdateCoordinator
from .data import AinaData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import AinaConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR]


def create_client(hass: HomeAssistant, email: str, password: str) -> AinaApiClient:
    """Create a client with its own cookie jar (Aina's session lives in cookies)."""
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
    return AinaApiClient(email=email, password=password, session=session)


async def async_setup_entry(hass: HomeAssistant, entry: AinaConfigEntry) -> bool:
    """Set up Elenia Aina from a config entry."""
    client = create_client(hass, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    coordinator = AinaDataUpdateCoordinator(hass, entry)
    entry.runtime_data = AinaData(client=client, coordinator=coordinator)

    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AinaConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
