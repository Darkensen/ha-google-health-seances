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
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .coordinator import (
    ExerciseConfigEntry,
    ExerciseData,
    exercise_duration,
    goal_for,
    has_goals,
    intense_minutes,
    zone_minutes,
)
from .entity import ExerciseEntity, async_remove_goal_entities
from .health_sensor import HEART_SENSORS, SLEEP_SENSORS, HeartSensor, SleepSensor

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
        "elevation_gain": _scaled(metrics.elevation_gain_millimeters, 1000),
        "average_heart_rate": metrics.average_heart_rate_beats_per_minute,
        "light": zone_minutes(exercise, "light"),
        "moderate": zone_minutes(exercise, "moderate"),
        "vigorous": zone_minutes(exercise, "vigorous"),
        "peak": zone_minutes(exercise, "peak"),
    }


def _heart_rate(data: ExerciseData) -> dict[str, Any]:
    """Return the average heart rate of each minute of the last session."""
    curve = data.last_heart_rate
    return {
        "heart_rate": [
            [minute.isoformat(), rate]
            for minute, rate in (curve.minutes if curve else [])
        ]
    }


def _splits(data: ExerciseData) -> dict[str, Any]:
    """Return each kilometer of the last session, with GPS only."""
    if data.last is None:
        return {}
    minutes = data.last_heart_rate.minutes if data.last_heart_rate else []
    splits = []
    for item in data.last.split_summaries or data.last.splits:
        # Google leaves out the heart rate of a split, so take it from the curve.
        rates = [
            rate
            for minute, rate in minutes
            if item.start_time <= minute < item.end_time
        ]
        speed = item.metrics_summary.average_speed_millimeters_per_second
        splits.append(
            {
                "start": item.start_time.isoformat(),
                "end": item.end_time.isoformat(),
                "kilometers": _scaled(
                    item.metrics_summary.distance_millimeters, 1_000_000
                ),
                "kilometers_per_hour": (
                    None if speed is None else round(speed * 3.6 / 1000, 1)
                ),
                "average_heart_rate": (
                    round(sum(rates) / len(rates)) if rates else None
                ),
            }
        )
    return {"splits": splits}


@dataclass(frozen=True, kw_only=True)
class ExerciseSensorDescription(SensorEntityDescription):
    """Describe a sensor computed from all the sessions."""

    value_fn: Callable[[ExerciseData], datetime | StateType]
    attributes_fn: Callable[[ExerciseData], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class LastExerciseSensorDescription(SensorEntityDescription):
    """Describe a sensor about the last session."""

    value_fn: Callable[[Exercise], datetime | StateType]
    attributes_fn: Callable[[ExerciseData], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class GoalSensorDescription(SensorEntityDescription):
    """Describe a sensor about the goal of the day, from the goal and what is done."""

    value_fn: Callable[[int, float], float]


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
        attributes_fn=_splits,
    ),
    LastExerciseSensorDescription(
        key="last_elevation_gain",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
        value_fn=lambda item: _scaled(
            item.metrics_summary.elevation_gain_millimeters, 1000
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
            value_fn=lambda item, zone=zone: zone_minutes(item, zone),
        )
        for zone in ("light", "moderate", "vigorous", "peak")
    ),
)

WEEK_SENSORS: tuple[ExerciseSensorDescription, ...] = (
    ExerciseSensorDescription(
        key="last_max_heart_rate",
        native_unit_of_measurement="bpm",
        value_fn=lambda data: (
            data.last_heart_rate.maximum if data.last_heart_rate else None
        ),
        attributes_fn=_heart_rate,
    ),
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
        value_fn=lambda data: intense_minutes(data.week),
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


GOAL_SENSORS: tuple[GoalSensorDescription, ...] = (
    GoalSensorDescription(
        key="goal_today",
        value_fn=lambda goal, done: goal,
    ),
    GoalSensorDescription(
        key="goal_done_today",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda goal, done: done,
    ),
    GoalSensorDescription(
        key="goal_remaining_today",
        value_fn=lambda goal, done: max(0, goal - done),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ExerciseConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data.exercise
    health = entry.runtime_data.health
    entities: list[SensorEntity] = [
        *(LastExerciseSensor(coordinator, item) for item in LAST_SENSORS),
        *(ExerciseSensor(coordinator, item) for item in WEEK_SENSORS),
        *(SleepSensor(health, item) for item in SLEEP_SENSORS),
        *(HeartSensor(health, item) for item in HEART_SENSORS),
    ]
    if has_goals(entry):
        entities.extend(GoalSensor(coordinator, item) for item in GOAL_SENSORS)
    else:
        async_remove_goal_entities(hass, entry, "sensor", GOAL_SENSORS)
    async_add_entities(entities)


class LastExerciseSensor(ExerciseEntity, SensorEntity):
    """Sensor about the last session."""

    entity_description: LastExerciseSensorDescription
    _unrecorded_attributes = frozenset({"splits"})

    @property
    def native_value(self) -> datetime | StateType:
        """Return the state of the sensor."""
        if (last := self.coordinator.data.last) is None:
            return None
        return self.entity_description.value_fn(last)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details of the session."""
        if (attributes_fn := self.entity_description.attributes_fn) is None:
            return None
        return attributes_fn(self.coordinator.data)


class ExerciseSensor(ExerciseEntity, SensorEntity):
    """Sensor computed from all the sessions."""

    entity_description: ExerciseSensorDescription
    _unrecorded_attributes = frozenset({"heart_rate", "sessions"})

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


class GoalSensor(ExerciseEntity, SensorEntity):
    """Sensor about the goal of the day."""

    entity_description: GoalSensorDescription
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> float:
        """Return the state of the sensor."""
        today = dt_util.now().date()
        return self.entity_description.value_fn(
            goal_for(self.coordinator.config_entry, today),
            self.coordinator.data.intense_on(today),
        )
