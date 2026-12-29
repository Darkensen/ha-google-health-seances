"""Coordinator for Google Health exercise sessions."""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from google_health_api import GoogleHealthApi
from google_health_api.exceptions import GoogleHealthApiError
from google_health_api.model import Exercise
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DAYS, DOMAIN, SOURCE_DOMAIN

if TYPE_CHECKING:
    from .health import HealthCoordinator

_LOGGER = logging.getLogger(__name__)

POLLING_INTERVAL = timedelta(minutes=15)
HISTORY = timedelta(days=30)
WEEK = timedelta(days=7)
PAGE_SIZE = 25
HEART_RATE_PAGE_SIZE = 1000
# Leave out false starts, and sessions the watch was never told to stop.
MIN_DURATION = timedelta(minutes=1)
MAX_DURATION = timedelta(hours=12)


@dataclass
class RuntimeData:
    """Coordinators of the config entry."""

    exercise: ExerciseCoordinator
    health: HealthCoordinator


type ExerciseConfigEntry = ConfigEntry[RuntimeData]


@callback
def async_get_api(hass: HomeAssistant) -> GoogleHealthApi | None:
    """Return the API client of the loaded Google Health entry.

    It is looked up on each use because reloading that entry replaces the client.
    """
    for entry in hass.config_entries.async_entries(SOURCE_DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        # Only set when the activity scope, which covers exercises, was granted.
        if (coordinator := entry.runtime_data.activity_coordinator) is not None:
            return coordinator.api
    return None


def exercise_duration(exercise: Exercise) -> timedelta:
    """Return the active duration, or the elapsed time when it is missing."""
    if exercise.active_duration is not None:
        return exercise.active_duration
    assert exercise.end_time is not None
    return exercise.end_time - exercise.start_time


def zone_minutes(exercise: Exercise, zone: str) -> float | None:
    """Return the minutes spent in a heart rate zone.

    The API omits the zones that were not reached.
    """
    if (zones := exercise.metrics_summary.heart_rate_zone_durations) is None:
        return None
    duration: timedelta = getattr(zones, f"{zone}_time") or timedelta()
    return round(duration.total_seconds() / 60, 1)


def intense_minutes(exercises: list[Exercise]) -> float:
    """Return the minutes spent in the vigorous and peak zones."""
    return round(
        sum(
            (zone_minutes(item, "vigorous") or 0) + (zone_minutes(item, "peak") or 0)
            for item in exercises
        ),
        1,
    )


@dataclass
class HeartRateCurve:
    """Heart rate during a session."""

    maximum: int
    # Start of each minute and its average
    minutes: list[tuple[datetime, int]]


async def async_heart_rate(
    api: GoogleHealthApi, exercise: Exercise
) -> HeartRateCurve | None:
    """Fetch the heart rate during a session."""
    result = await api.heart_rate.list(
        start_time=exercise.start_time,
        end_time=exercise.end_time,
        page_size=HEART_RATE_PAGE_SIZE,
    )
    maximum = 0
    by_minute: dict[datetime, list[int]] = {}
    async for page in result:
        for point in page.data_points:
            rate = point.data.beats_per_minute
            maximum = max(maximum, rate)
            minute = point.data.sample_time.physical_time.replace(
                second=0, microsecond=0
            )
            by_minute.setdefault(minute, []).append(rate)
    if not by_minute:
        return None
    return HeartRateCurve(
        maximum,
        [
            (minute, round(sum(rates) / len(rates)))
            for minute, rates in sorted(by_minute.items())
        ],
    )


def has_goals(entry: ExerciseConfigEntry) -> bool:
    """Return if a goal is set for at least one day."""
    return any(entry.options.get(day) for day in DAYS)


def goal_for(entry: ExerciseConfigEntry, day: date) -> int:
    """Return the goal of a day in minutes, 0 for a rest day."""
    return int(entry.options.get(DAYS[day.weekday()], 0))


@dataclass
class ExerciseData:
    """Finished sessions, last finished first."""

    sessions: list[Exercise] = field(default_factory=list)
    last_heart_rate: HeartRateCurve | None = None

    @property
    def last(self) -> Exercise | None:
        """Return the session that finished last."""
        return self.sessions[0] if self.sessions else None

    def since(self, start: datetime) -> list[Exercise]:
        """Return the sessions started after a given time."""
        return [item for item in self.sessions if item.start_time >= start]

    def intense_on(self, day: date) -> float:
        """Return the intense minutes of the sessions started on a local day."""
        return intense_minutes(
            [
                item
                for item in self.sessions
                if dt_util.as_local(item.start_time).date() == day
            ]
        )

    @property
    def week(self) -> list[Exercise]:
        """Return the sessions of the last seven days."""
        return self.since(dt_util.utcnow() - WEEK)


class ExerciseCoordinator(DataUpdateCoordinator[ExerciseData]):
    """Fetch the exercise sessions of the last 30 days."""

    config_entry: ExerciseConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ExerciseConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=POLLING_INTERVAL,
            config_entry=entry,
        )
        # Heart rate of the last session, by its start and end
        self._heart_rate: dict[tuple[datetime, datetime | None], HeartRateCurve] = {}

    async def _async_heart_rate(
        self, api: GoogleHealthApi, exercise: Exercise
    ) -> HeartRateCurve | None:
        """Return the heart rate during a session, read once."""
        key = (exercise.start_time, exercise.end_time)
        if key not in self._heart_rate:
            try:
                curve = await async_heart_rate(api, exercise)
            except GoogleHealthApiError as err:
                # The session itself is worth showing without it.
                _LOGGER.debug("No heart rate for the last session: %s", err)
                return None
            if curve is None:
                return None
            self._heart_rate = {key: curve}
        return self._heart_rate[key]

    async def _async_update_data(self) -> ExerciseData:
        """Fetch data from the API."""
        if (api := async_get_api(self.hass)) is None:
            raise UpdateFailed("The Google Health integration is not loaded")

        sessions: list[Exercise] = []
        try:
            # The API filters on local (civil) time.
            result = await api.exercise.list(
                start_time=dt_util.now() - HISTORY, page_size=PAGE_SIZE
            )
            async for page in result:
                sessions.extend(point.data for point in page.data_points)
        except GoogleHealthApiError as err:
            # Re-authentication is left to the Google Health integration.
            raise UpdateFailed(f"Google Health API error: {err}") from err

        finished = [
            item
            for item in sessions
            if item.end_time is not None
            and MIN_DURATION <= exercise_duration(item) <= MAX_DURATION
        ]
        # Sessions may overlap: the last one is the one that finished last.
        finished.sort(key=lambda item: (item.end_time, item.start_time), reverse=True)
        return ExerciseData(
            finished,
            await self._async_heart_rate(api, finished[0]) if finished else None,
        )
