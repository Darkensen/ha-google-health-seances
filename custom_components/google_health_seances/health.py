"""Coordinator for the sleep and heart details the built-in integration leaves out."""

import logging
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from google_health_api.exceptions import (
    GoogleHealthApiError,
    HealthApiForbiddenException,
)
from google_health_api.model import (
    DailyHeartRateVariability,
    DailySleepTemperatureDerivations,
    HeartRateZone,
    RespiratoryRateSleepSummary,
    Sleep,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import async_get_api

if TYPE_CHECKING:
    from .coordinator import ExerciseConfigEntry

_LOGGER = logging.getLogger(__name__)

POLLING_INTERVAL = timedelta(hours=1)
WEEK = timedelta(days=7)
DAILY_PAGE_SIZE = 7
SLEEP_PAGE_SIZE = 25


@dataclass
class HealthData:
    """Latest values, None or empty when the account has none."""

    zones: list[HeartRateZone] = field(default_factory=list)
    temperature: DailySleepTemperatureDerivations | None = None
    variability: DailyHeartRateVariability | None = None
    breathing: RespiratoryRateSleepSummary | None = None
    # Finished sleeps with a summary, newest first
    nights: list[Sleep] = field(default_factory=list)
    naps: list[Sleep] = field(default_factory=list)

    @property
    def night(self) -> Sleep | None:
        """Return the last night."""
        return self.nights[0] if self.nights else None

    @property
    def week_nights(self) -> list[Sleep]:
        """Return the nights that ended in the last seven days."""
        return _since(self.nights, WEEK)

    @property
    def week_naps(self) -> list[Sleep]:
        """Return the naps that ended in the last seven days."""
        return _since(self.naps, WEEK)


def _since(sleeps: list[Sleep], period: timedelta) -> list[Sleep]:
    """Return the sleeps that ended within a period."""
    start = dt_util.utcnow() - period
    return [item for item in sleeps if item.end_time and item.end_time >= start]


def _latest(points: list[Any], key: str) -> Any | None:
    """Return the newest item, the API does not promise any order."""

    def when(item: Any) -> Any:
        value = getattr(item, key)
        return (
            (value.year or 0, value.month or 0, value.day or 0)
            if key == "date"
            else value
        )

    return max(points, key=when, default=None)


class HealthCoordinator(DataUpdateCoordinator[HealthData]):
    """Fetch sleep and heart details every hour."""

    config_entry: ExerciseConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ExerciseConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_health",
            update_interval=POLLING_INTERVAL,
            config_entry=entry,
        )

    async def _fetch(self, request: Awaitable[Any]) -> list[Any]:
        """Return the items of a request, none when access was not granted."""
        try:
            result = await request
        except HealthApiForbiddenException as err:
            _LOGGER.debug("No access to some Google Health data: %s", err)
            return []
        return [point.data for point in result.data_points]

    async def _async_update_data(self) -> HealthData:
        """Fetch data from the API."""
        if (api := async_get_api(self.hass)) is None:
            raise UpdateFailed("The Google Health integration is not loaded")
        try:
            zones = await self._fetch(
                api.daily_heart_rate_zones.list(page_size=DAILY_PAGE_SIZE)
            )
            temperatures = await self._fetch(
                api.daily_sleep_temperature_derivations.list(page_size=DAILY_PAGE_SIZE)
            )
            variabilities = await self._fetch(
                api.daily_heart_rate_variability.list(page_size=DAILY_PAGE_SIZE)
            )
            breathings = await self._fetch(
                api.respiratory_rate_sleep_summary.list(page_size=DAILY_PAGE_SIZE)
            )
            sleeps = await self._fetch(api.sleep.list(page_size=SLEEP_PAGE_SIZE))
        except GoogleHealthApiError as err:
            raise UpdateFailed(f"Google Health API error: {err}") from err

        sleeps = [item for item in sleeps if item.end_time and item.summary]
        sleeps.sort(key=lambda item: item.end_time, reverse=True)
        day_zones = _latest(zones, "date")
        return HealthData(
            zones=day_zones.heart_rate_zones if day_zones else [],
            temperature=_latest(temperatures, "date"),
            variability=_latest(variabilities, "date"),
            breathing=_latest(breathings, "start_time"),
            nights=[item for item in sleeps if not _is_nap(item)],
            naps=[item for item in sleeps if _is_nap(item)],
        )


def _is_nap(sleep: Sleep) -> bool:
    """Return if a sleep was recorded as a nap."""
    return bool(sleep.metadata and sleep.metadata.nap)
