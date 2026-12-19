"""Custom types for aina."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .api import AinaApiClient
    from .coordinator import AinaDataUpdateCoordinator


type AinaConfigEntry = ConfigEntry[AinaData]


@dataclass
class AinaData:
    """Data for the Elenia Aina integration."""

    client: AinaApiClient
    coordinator: AinaDataUpdateCoordinator
    integration: Integration
