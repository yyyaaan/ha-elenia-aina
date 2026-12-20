"""Custom types for Elenia Aina."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .api import AinaApiClient
    from .coordinator import AinaDataUpdateCoordinator


type AinaConfigEntry = ConfigEntry[AinaData]


@dataclass
class AinaData:
    """Runtime data for an Elenia Aina config entry."""

    client: AinaApiClient
    coordinator: AinaDataUpdateCoordinator
