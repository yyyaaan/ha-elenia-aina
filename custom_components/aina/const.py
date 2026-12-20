"""Constants for Elenia Aina."""

from datetime import timedelta
from logging import Logger, getLogger
from zoneinfo import ZoneInfo

LOGGER: Logger = getLogger(__package__)

DOMAIN = "aina"
ATTRIBUTION = "Data provided by Elenia"

CONF_FIXED_PRICE = "fixed_price"

# Elenia's "day" (API day= parameter, daily resets) is the Finnish calendar day, whatever HA's own time zone is.
ELENIA_TZ = ZoneInfo("Europe/Helsinki")

# 5-min readings arrive with about 15 min lag.
UPDATE_INTERVAL = timedelta(minutes=10)
