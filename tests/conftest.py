"""Shared fixtures for Elenia Aina tests."""

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant.common import MockConfigEntry

from custom_components.aina.const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Generator

USER_INPUT = {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret"}


@pytest.fixture
def mock_get_data() -> Generator[AsyncMock]:
    """Patch the API client's fetch, which config flow and coordinator share."""
    with patch(
        "custom_components.aina.api.AinaApiClient.async_get_data",
        return_value={"body": "sample"},
    ) as mock:
        yield mock


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry for the integration."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=USER_INPUT[CONF_USERNAME],
        unique_id="user-example-com",
        data=USER_INPUT,
    )
