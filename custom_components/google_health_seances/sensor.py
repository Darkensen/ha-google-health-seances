"""Sensors for Google Health exercise sessions."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from google_health_api.model import Exercise
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfEnergy,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import (
    ExerciseConfigEntry,
    ExerciseCoordinator,
    ExerciseData,
    exercise_duration,
)

PARALLEL_UPDATES = 0

# Parts of the exercise types. Table tennis is recorded as TENNIS on this watch,
# and the exercise bike as SPINNING or ELLIPTICAL.
TABLE_TENNIS = ("TENNIS",)
CYCLING = ("BIK", "CYCL", "SPINNING", "ELLIPTICAL")


def _minutes(duration: timedelta | None) -> float | None:
    """Convert a duration to minutes."""
    return None if duration is None else round(duration.total_seconds() / 60, 1)


def _scaled(value: float | None, divisor: float) -> float | None:
    """Convert a value from the API's milli-units."""
    return None if value is None else value / divisor


def _zone(exercise: Exercise, zone: str) -> float | None:
    """Return the minutes spent in a heart rate zone.

    The API omits the zones that were not reached.
    """
    if (zones := exercise.metrics_summary.heart_rate_zone_durations) is None:
        return None
    return _minutes(getattr(zones, f"{zone}_time") or timedelta())


def _week_minutes(data: ExerciseData, *keywords: str) -> float:
    """Return the minutes of the last seven days for matching exercise types."""
    return round(
        sum(
            exercise_duration(item).total_seconds() / 60
            for item in data.week
            if any(keyword in item.exercise_type.upper() for keyword in keywords)
        ),
        1,
    )


def _summary(exercise: Exercise) -> dict[str, Any]:
    """Return the main figures of a session."""
    metrics = exercise.metrics_summary
    return {
        "sport": exercise.display_name,
        "type": exercise.exercise_type,
        "start": exercise.start_time.isoformat(),
        "minutes": _minutes(exercise_duration(exercise)),
        "average_heart_rate": metrics.average_heart_rate_beats_per_minute,
        "light": _zone(exercise, "light"),
        "moderate": _zone(exercise, "moderate"),
        "vigorous": _zone(exercise, "vigorous"),
        "peak": _zone(exercise, "peak"),
    }


@dataclass(frozen=True, kw_only=True)
class ExerciseSensorDescription(SensorEntityDescription):
    """Describe a sensor computed from all the sessions."""

    value_fn: Callable[[ExerciseData], datetime | StateType]
    attributes_fn: Callable[[ExerciseData], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class LastExerciseSensorDescription(SensorEntityDescription):
    """Describe a sensor about the last session."""

    value_fn: Callable[[Exercise], datetime | StateType]


LAST_SENSORS: tuple[LastExerciseSensorDescription, ...] = (
    LastExerciseSensorDescription(
        key="last_sport",
        value_fn=lambda item: item.display_name,
    ),
    LastExerciseSensorDescription(
        key="last_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda item: item.start_time,
    ),
    LastExerciseSensorDescription(
        key="last_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda item: _minutes(exercise_duration(item)),
    ),
    LastExerciseSensorDescription(
        key="last_average_heart_rate",
        native_unit_of_measurement="bpm",
        value_fn=lambda item: item.metrics_summary.average_heart_rate_beats_per_minute,
    ),
    LastExerciseSensorDescription(
        key="last_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=1,
        value_fn=lambda item: _scaled(
            item.metrics_summary.distance_millimeters, 1_000_000
        ),
    ),
    LastExerciseSensorDescription(
        key="last_average_speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        suggested_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=1,
        value_fn=lambda item: _scaled(
            item.metrics_summary.average_speed_millimeters_per_second, 1000
        ),
    ),
    LastExerciseSensorDescription(
        key="last_calories",
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
        value_fn=lambda item: item.metrics_summary.calories_kcal,
    ),
    *(
        LastExerciseSensorDescription(
            key=f"last_{zone}",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            suggested_display_precision=0,
            value_fn=lambda item, zone=zone: _zone(item, zone),
        )
        for zone in ("light", "moderate", "vigorous", "peak")
    ),
)

WEEK_SENSORS: tuple[ExerciseSensorDescription, ...] = (
    ExerciseSensorDescription(
        key="week_count",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.week),
        attributes_fn=lambda data: {
            "sessions": [_summary(item) for item in data.sessions]
        },
    ),
    ExerciseSensorDescription(
        key="week_intense",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda data: round(
            sum(
                (_zone(item, "vigorous") or 0) + (_zone(item, "peak") or 0)
                for item in data.week
            ),
            1,
        ),
    ),
    ExerciseSensorDescription(
        key="week_table_tennis",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda data: _week_minutes(data, *TABLE_TENNIS),
    ),
    ExerciseSensorDescription(
        key="week_cycling",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda data: _week_minutes(data, *CYCLING),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ExerciseConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(LastExerciseSensor(coordinator, item) for item in LAST_SENSORS),
            *(ExerciseSensor(coordinator, item) for item in WEEK_SENSORS),
        ]
    )


class ExerciseBaseSensor(CoordinatorEntity[ExerciseCoordinator], SensorEntity):
    """Base class for the sensors."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ExerciseCoordinator, description: SensorEntityDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, entry_id)},
            name="Séances de sport",
        )


class LastExerciseSensor(ExerciseBaseSensor):
    """Sensor about the last session."""

    entity_description: LastExerciseSensorDescription

    @property
    def native_value(self) -> datetime | StateType:
        """Return the state of the sensor."""
        if (last := self.coordinator.data.last) is None:
            return None
        return self.entity_description.value_fn(last)


class ExerciseSensor(ExerciseBaseSensor):
    """Sensor computed from all the sessions."""

    entity_description: ExerciseSensorDescription
    _unrecorded_attributes = frozenset({"sessions"})

    @property
    def native_value(self) -> datetime | StateType:
        """Return the state of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the list of recent sessions."""
        if (attributes_fn := self.entity_description.attributes_fn) is None:
            return None
        return attributes_fn(self.coordinator.data)
