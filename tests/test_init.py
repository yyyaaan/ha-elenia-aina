"""Tests for setting up and unloading the integration."""

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.aina.api import AinaApiClientAuthenticationError
from custom_components.aina.const import DOMAIN

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def test_setup_and_unload(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
    mock_get_data: AsyncMock,
) -> None:
    """The entry loads, creates its sensor and unloads cleanly."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    mock_get_data.assert_awaited_once()

    entities = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)
    assert [e.domain for e in entities] == ["sensor"]
    assert entities[0].platform == DOMAIN
    assert hass.states.get(entities[0].entity_id).state == "sample"

    device = dr.async_get(hass).async_get(entities[0].device_id)
    assert device.name == "Elenia"
    assert device.manufacturer == "Elenia"

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_auth_failure(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_get_data: AsyncMock
) -> None:
    """An auth error on first refresh fails setup (reauth step not built yet)."""
    mock_get_data.side_effect = AinaApiClientAuthenticationError("expired")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
